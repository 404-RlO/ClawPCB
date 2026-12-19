"""Board-local evidence. No configuration or data outside the supplied board."""
import json


def require(ok, message):
    if not ok:
        raise ValueError(message)


def receipts(log):
    """A positive view receipt must follow a real offer in this log."""
    offered, seen, events = set(), set(), []
    for line in log.read_text('utf-8-sig').splitlines():
        if not line.strip():
            continue
        e = json.loads(line)
        if 'ack' in e:
            require(e['ack'] in offered, 'ack before image offer')
            seen.add(e['ack'])
        else:
            events.append(e)
            offered.update(x['id'] for x in e.get('items',()) if not x.get('skip'))
    return events, seen


def schematic_pages(events, seen):
    return {e['png'] for e in events if e.get('tag') == 'sch' and e.get('mode') == 'png'
            and e.get('items') and all(x['id'] in seen for x in e['items'])}


def plane_issues(ground):
    if ground is None:
        return None
    return [net for net, groups in ground['ground'].items()
            if len(groups) != 1 or any(group['tied'] for group in groups)]


CAM_KEYS = ('opens', 'shorts', 'missing')


def measured(fb, pcb):
    cam, ground = fb.get('cam'), fb.get('ground')
    error = fb.get('measurementError') or {}
    details = None
    if cam is not None:
        require(cam.get('source') == pcb, 'CAM source mismatch')
        require(all(isinstance(cam.get(k), list) for k in CAM_KEYS), 'malformed CAM')
        details = {k: len(cam[k]) for k in CAM_KEYS}
    issues = None
    if ground is not None:
        require(ground.get('source') == pcb, 'ground source mismatch')
        require(isinstance(ground.get('ground'), dict) and isinstance(ground.get('missing'), list),
                'malformed ground evidence')
        planes = plane_issues(ground)
        require(planes == fb.get('planeIssues'), 'inconsistent plane issues')
        # Missing ground probes also invalidate this check even if no net was split.
        issues = len(planes) + len(ground['missing'])
    if error.get('stage') == 'cam':
        details = None
        issues = None
    if error.get('stage') == 'ground':
        issues = None
    def state(stage, count):
        if error.get('stage') == stage:
            return 'ERROR'
        if count is None:
            return 'UNKNOWN'
        return 'FAIL' if count else 'PASS'
    count = sum(details.values()) if details is not None else None
    return dict(cam=count, camDetails=details, camStatus=state('cam', count),
                groundIssues=issues, groundStatus=state('ground', issues),
                measurementError=error or None)
