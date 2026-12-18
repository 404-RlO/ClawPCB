"""Local Codex telemetry. No prompts, tool content, reasoning or images in reports."""

import argparse
import csv
import json
import re
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

KEYS = ("input_tokens", "cached_input_tokens", "output_tokens", "total_tokens")
FIELDS = (
    "input",
    "cached",
    "output",
    "total",
    "uncached_input",
    "uncached_io",
    "first_uncached_input",
    "io_ex_first_input",
    "images",
    "requests",
)


def instant(s):
    d = datetime.fromisoformat(s)
    if d.tzinfo is None:
        raise ValueError("Use ISO time with Z or UTC offset")
    return d.astimezone(UTC)


def metadata(file):
    with file.open(encoding="utf-8-sig") as f:
        j = json.loads(f.readline())
    if j["type"] != "session_meta":
        raise ValueError("Missing session_meta")
    p = j["payload"]
    source = p.get("source")
    spawn = (
        source.get("subagent", {}).get("thread_spawn", {})
        if isinstance(source, dict)
        else {}
    )
    return (
        str(UUID(p["id"])),
        spawn.get("parent_thread_id"),
        p.get("agent_path") or "/root",
    )


def discover(root, ids, children):
    # Read first-line metadata only for candidate sessions. Never parse unrelated bodies.
    wanted = {str(UUID(x)) for x in ids}
    known = {}
    for f in root.glob("20??/??/??/rollout-*.jsonl"):
        tail = f.stem[-36:]
        if tail not in wanted and not children:
            continue
        try:
            uid, parent, _ = metadata(f)
        except (ValueError, KeyError, OSError, TypeError):
            if tail in wanted:
                raise
            continue
        if uid != tail:
            continue
        if uid in known:
            raise ValueError("Duplicate thread file: " + uid)
        known[uid] = (parent, f)
    if wanted - known.keys():
        raise ValueError("Thread not found: " + str(wanted - known.keys()))
    if children:
        while True:
            new = {uid for uid, (par, _) in known.items() if par in wanted} - wanted
            if not new:
                break
            wanted.update(new)
    return [known[x][1] for x in sorted(wanted)]


def action(p):
    name = p.get("name", "")
    if name in (
        "spawn_agent",
        "followup_task",
        "send_message",
        "wait_agent",
        "list_agents",
        "interrupt_agent",
    ):
        return "coordination"
    if name == "view_image":
        return "image"
    if name not in ("exec", "exec_command", "apply_patch", "write_stdin", "wait"):
        return "other_tool"
    cmd = str(p.get("input") or p.get("arguments", "")).lower()
    if "view_image" in cmd:
        return "image"
    if (
        re.search(r"apply_patch|set-content|write_text|writefile|out-file", cmd)
        or name == "apply_patch"
    ):
        return "edit"
    if re.search(
        r"\bdrc\b|check\.py|grade\.py|diagnose\.py|refill|reopen|verify\.py", cmd
    ):
        return "check"
    if re.search(
        r"\.kicad_|\b(task|parts|survey|pads|strategy|plan)\.json|brief\.py|\.epcb2|bom\.csv",
        cmd,
    ):
        return "board"
    if re.search(r"get-content|select-string|\b(rg|cat|head|tail)\b|\.read_text", cmd):
        return "other_read"
    return "execution"


def scan(path, start=None, end=None):
    uid, parent, agent = metadata(path)
    rows, notes = [], Counter()
    prev = (0,) * 4
    last_context = None
    calls, received, sent = {}, set(), set()
    sent_ids, carry = set(), set()
    carry_images = 0
    images = 0
    sequence = 0
    baseline = False
    pending, pending_images = set(), 0
    with path.open(encoding="utf-8-sig") as f:
        for no, line in enumerate(f, 1):
            try:
                j = json.loads(line)
            except ValueError:
                if not line.endswith("\n"):
                    notes["incomplete_tail"] += 1
                    break
                raise ValueError(f"{uid} invalid JSON line {no}") from None
            kind, p = j.get("type"), j.get("payload") or {}
            t = p.get("type")
            if kind == "compacted":
                last_context = None
                notes["compactions"] += 1
            if kind == "response_item":
                if t in ("function_call", "custom_tool_call"):
                    tag = action(p)
                    calls[p.get("call_id")] = tag
                    sent.add(tag)
                    sent_ids.add(p.get("call_id"))
                elif t in ("function_call_output", "custom_tool_call_output"):
                    call_id = p.get("call_id")
                    next_request = call_id in sent_ids
                    (carry if next_request else received).add(
                        calls.pop(call_id, "other_tool")
                    )
                    body = p.get("output")
                    if isinstance(body, list):
                        count = sum(
                            isinstance(x, dict) and x.get("type") == "input_image"
                            for x in body
                        )
                        if next_request:
                            carry_images += count
                        else:
                            images += count
                elif t == "message" and p.get("role") == "user":
                    received.add("user")
                    images += sum(
                        isinstance(x, dict) and x.get("type") == "input_image"
                        for x in p.get("content", [])
                    )
                continue
            if kind != "event_msg" or t != "token_count":
                continue
            info = p.get("info") or {}
            v = info.get("total_token_usage")
            if not v:
                continue
            when = instant(j["timestamp"])
            if end and when >= end:
                break
            if any(type(v.get(k)) is not int for k in KEYS):
                raise ValueError(f"{uid} invalid counters at {no}")
            cur = tuple(v[k] for k in KEYS)
            if cur == prev:
                continue
            a, c, o, total = (x - y for x, y in zip(cur, prev))
            if min(a, c, o) < 0 or c > a or a + o != total:
                raise ValueError(f"{uid} counter reset or inconsistent at line {no}")
            single = info.get("last_token_usage")
            merged = bool(
                single and tuple(single.get(k) for k in KEYS) != (a, c, o, total)
            )
            prev = cur
            sequence += 1
            if merged:
                notes["non_single_delta"] += 1
            growth = None if merged or last_context is None else a - last_context
            if growth is not None and growth < 0:
                notes["context_shrink"] += 1
                growth = None
            # Some clients write outputs before the token_count of the call itself.
            # Only use the preceding request's tools for input attribution.
            current = pending | received
            now_images = pending_images + images
            incoming = (
                "image"
                if now_images
                else (
                    "initial"
                    if not baseline
                    else "+".join(sorted(current)) or "continuation"
                )
            )
            if not start or when >= start:
                first = a - c if not baseline else 0
                row = {
                    "thread": uid,
                    "parent": parent,
                    "agent": agent,
                    "seq": sequence,
                    "utc": when.isoformat(),
                    "incoming": incoming,
                    "action": "+".join(sorted(sent)) or "text",
                    "context_delta": growth,
                    "combined": merged,
                }
                row.update(
                    zip(
                        FIELDS,
                        (
                            a,
                            c,
                            o,
                            total,
                            a - c,
                            total - c,
                            first,
                            total - c - first,
                            now_images,
                            1,
                        ),
                    )
                )
                rows.append(row)
            pending, pending_images = carry, carry_images
            sent_ids, carry, carry_images = set(), set(), 0
            received, sent, images = set(), set(), 0
            baseline = True
            last_context = None if merged else a + o
    if not rows:
        notes["no_samples_in_range"] += 1
    if pending_images:
        notes["image_without_following_sample"] += pending_images
    return rows, dict(notes)


def sums(rows):
    return {k: sum(x[k] for x in rows) for k in FIELDS}


def group(rows, key):
    groups = defaultdict(list)
    for x in rows:
        groups[x[key]].append(x)
    result = {}
    for k, v in sorted(groups.items()):
        result[k] = sums(v)
        if key == "incoming":
            context = [r["context_delta"] for r in v if r["context_delta"] is not None]
            result[k].update(
                context_delta_sum=sum(context), context_samples=len(context)
            )
    return result


def report(paths, start=None, end=None):
    if start and end and start >= end:
        raise ValueError("Empty time window")
    rows, warnings, agents = [], {}, {}
    for f in paths:
        uid, parent, name = metadata(f)
        if uid in agents:
            raise ValueError("Duplicate thread: " + uid)
        sub, notes = scan(f, start, end)
        agents[uid] = dict(agent=name, parent=parent, **sums(sub))
        if notes:
            warnings[uid] = notes
        rows.extend(sub)
    if not rows:
        raise ValueError("No token_count samples in selected threads/time range")
    rows.sort(key=lambda r: (r["utc"], r["thread"], r["seq"]))
    summary = {
        "start": start and start.isoformat(),
        "end": end and end.isoformat(),
        "totals": sums(rows),
        "agents": agents,
        "by_incoming": group(rows, "incoming"),
        "by_action": group(rows, "action"),
        "warnings": warnings,
    }
    return summary, rows


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("files", nargs="*", type=Path)
    p.add_argument("--thread", action="append", default=[])
    p.add_argument("--children", action="store_true")
    p.add_argument("--sessions", type=Path, default=Path.home() / ".codex/sessions")
    p.add_argument("--since", type=instant)
    p.add_argument("--until", type=instant)
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    if a.children and not a.thread:
        p.error("--children requires --thread")
    if not (a.files or a.thread):
        p.error("Specify session JSONL or --thread UUID")
    paths = a.files + (discover(a.sessions, a.thread, a.children) if a.thread else [])
    summary, rows = report(paths, a.since, a.until)
    if a.out:
        a.out.mkdir(parents=True, exist_ok=False)
        (a.out / "summary.json").write_text(
            json.dumps(summary, indent=2), encoding="utf8"
        )
        with (a.out / "requests.csv").open("x", encoding="utf-8-sig", newline="") as h:
            w = csv.DictWriter(h, fieldnames=rows[0])
            w.writeheader()
            w.writerows(rows)
        with (a.out / "agents.csv").open("x", encoding="utf-8-sig", newline="") as h:
            w = csv.DictWriter(h, fieldnames=["thread", "parent", "agent", *FIELDS])
            w.writeheader()
            for uid, agent in summary["agents"].items():
                w.writerow(dict(thread=uid, **agent))
    print(
        json.dumps(
            summary if not a.out else {k: summary[k] for k in ("totals", "warnings")},
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
