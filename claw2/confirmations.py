"""Chat consent: verify a new, exact user reply in the local Codex transcript.

No tool accepts an approval boolean. Only one explicitly identified local
conversation is read, bounded to its recent tail; unrelated chats are not read.
This is an application-level consent check, not an OS sandbox against an actor
that can rewrite the native Codex transcript or the platform state directly.
"""
from datetime import datetime
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import time
import uuid

from .design import DesignStore
from scripts.environment import ROOT


def canonical_question(pending):
    state = pending['snapshot']
    board = state['hardware']['board']
    parts = [{k: part[k] for k in ('id', 'type', 'attrs')} for part in state['hardware']['parts']]
    summary = {'需求': state['requirement'], '开发板': board, '器件': parts}
    if pending['phase'] == 'wiring':
        summary['接线'] = state['wiring']
    return pending['question_key'] + '\n请核对当前方案；选择确认才会进入下一阶段。\n' + json.dumps(summary, ensure_ascii=False, indent=2)


def view(pending):
    return {'accepted': False, 'status': 'awaiting_user', 'channel': 'codex_chat',
            'confirmation_id': pending['id'], 'project': pending['project'], 'phase': pending['phase'],
            'revision': pending['revision'], 'question': canonical_question(pending),
            'options': [pending['label'], '暂不确认'],
            'typed_reply': pending['label'] + ' ' + pending['nonce'],
            'next': '用Codex request_user_input_async向用户展示question/options，等真实回复后调用claw_complete_confirmation。thread_id取当前Codex任务ID或CODEX_THREAD_ID。不得把助手/工具文字当用户回执。'}


def directory():
    path = ROOT / '.local/plugin-confirmations'
    path.mkdir(parents=True, exist_ok=True)
    if path.resolve() != path:
        raise ValueError('确认目录不允许链接')
    return path


def save(pending):
    path = directory() / (pending['id'] + '.json')
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(pending, ensure_ascii=False, indent=2), 'utf-8')
    temporary.replace(path)


def load(confirmation_id):
    if not re.fullmatch(r'[a-f0-9]{32}', confirmation_id):
        raise ValueError('确认编号无效')
    path = directory() / (confirmation_id + '.json')
    if path.resolve() != path:
        raise ValueError('确认记录不允许链接')
    return json.loads(path.read_text('utf-8'))


def prepare(project, phase, revision):
    if phase not in {'hardware', 'wiring'}:
        raise ValueError('phase须为hardware或wiring')
    store = DesignStore(project)
    state = store.load()
    store.check_revision(state, revision)
    if not state['hardware'] or (phase == 'wiring' and (not state['hardware_confirmed'] or state['wiring'] is None)):
        raise ValueError('请先提出当前阶段的完整方案；接线确认还须硬件已确认')
    plan_hash = store.plan_hash(state)
    now = time.time()
    for path in directory().glob('*.json'):
        old = load(path.stem)
        if (old['status'] == 'pending' and old['project'] == project and old['phase'] == phase and
                old['revision'] == revision and old['plan_hash'] == plan_hash and old['expires_at'] > now):
            return view(old)
    nonce = uuid.uuid4().hex[:12]
    label = '确认硬件' if phase == 'hardware' else '确认接线'
    pending = {'id': uuid.uuid4().hex, 'project': project, 'phase': phase, 'revision': revision,
               'nonce': nonce, 'label': label, 'plan_hash': plan_hash, 'created_at': now,
               'expires_at': now + 1800, 'status': 'pending',
               'question_key': f'Hardware-CLAW {project} {label} r{revision} [{nonce}]',
               'snapshot': {k: state[k] for k in ('requirement', 'hardware', 'wiring')}}
    save(pending)
    return view(pending)


def decision(text, pending):
    if text.strip() == pending['label'] + ' ' + pending['nonce']:
        return True
    if text.strip() == '暂不确认 ' + pending['nonce']:
        return False
    # Only native user replies to an explicitly identified question qualify.
    match = re.fullmatch(r'\s*<send_user_message_question_reply>\s*(.*?)\s*</send_user_message_question_reply>\s*', text, re.S)
    if not match:
        return None
    try:
        replies = json.loads(match.group(1))
    except ValueError:
        return None
    if not isinstance(replies, list):
        return None
    for reply in replies:
        if not isinstance(reply, dict) or not isinstance(reply.get('question'), str) or not isinstance(reply.get('answer'), str):
            continue
        if pending['question_key'] not in reply['question']:
            continue
        if reply.get('answer', '').strip() == pending['label']:
            return True
        if reply.get('answer', '').strip() == '暂不确认':
            return False
    return None


def user_receipt(pending, thread_id, codex_home=None):
    if not re.fullmatch(r'[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}', thread_id):
        raise ValueError('请提供当前Codex会话ID，不能传入会话文件路径或同意文本')
    home = Path(codex_home or os.environ.get('CODEX_HOME') or (Path.home() / '.codex')).resolve()
    index = home / 'state_5.sqlite'
    if not index.is_file():
        raise ValueError('本地Codex会话索引不可用；确认仍未批准。需要本机持久化用户消息，不能由助手代填')
    with closing(sqlite3.connect(index.as_uri() + '?mode=ro', uri=True)) as connection:
        row = connection.execute('SELECT rollout_path FROM threads WHERE id=?', (thread_id,)).fetchone()
    if not row:
        raise ValueError('当前会话尚未写入本地索引，请核对thread_id后再读回执')
    source_name = row[0]
    # Codex's Windows index can store a local path with the extended-length
    # prefix. Normalize that representation before checking the allowed roots;
    # keep the same traversal/link checks and do not accept arbitrary UNC paths.
    if os.name == 'nt' and source_name.startswith('\\\\?\\') and re.match(r'^[A-Za-z]:[\\/]', source_name[4:]):
        source_name = source_name[4:]
    source = Path(source_name)
    if (source.resolve() != source or source.suffix != '.jsonl' or thread_id not in source.name or
            not any(source.is_relative_to(home / name) for name in ('sessions', 'archived_sessions'))):
        raise ValueError('会话来源不是允许的本地Codex记录')
    with source.open('rb') as file:
        header = json.loads(file.readline())
        if header.get('type') != 'session_meta' or header.get('payload', {}).get('id') != thread_id:
            raise ValueError('会话来源身份不匹配')
        file.seek(0, 2)
        start = max(0, file.tell() - 4 * 1024 * 1024)
        file.seek(start)
        if start:
            file.readline()
        while line := file.readline():
            if pending['nonce'].encode() not in line:
                continue
            try:
                item = json.loads(line)
                payload = item.get('payload', {})
                stamp = datetime.fromisoformat(item['timestamp'].replace('Z', '+00:00')).timestamp()
            except (ValueError, KeyError, TypeError):
                continue
            if (item.get('type') != 'response_item' or payload.get('type') != 'message' or
                    payload.get('role') != 'user' or not pending['created_at'] <= stamp <= pending['expires_at']):
                continue
            content = payload.get('content', [])
            text = '\n'.join(block.get('text', '') for block in content if isinstance(block, dict) and block.get('type') in {'input_text', 'text'})
            accepted = decision(text, pending)
            if accepted is not None:
                return {'accepted': accepted, 'thread_id': thread_id, 'message_id': payload.get('id'),
                        'timestamp': item['timestamp'], 'role': 'user', 'line_sha256': hashlib.sha256(line).hexdigest()}
    return None


def complete(confirmation_id, thread_id):
    pending = load(confirmation_id)
    store = DesignStore(pending['project'])
    state = store.load()
    if pending['status'] in {'accepted', 'declined'}:
        if pending['completed_revision'] != state['revision'] or pending['plan_hash'] != store.plan_hash(state):
            raise ValueError('方案已变化，旧确认回执不能复用')
        return {'accepted': pending['status'] == 'accepted', 'status': pending['status'], 'design': state}
    store.check_revision(state, pending['revision'])
    if pending['plan_hash'] != store.plan_hash(state) or time.time() > pending['expires_at']:
        raise ValueError('方案变化或确认请求已过期，请重新展示当前方案')
    receipt = user_receipt(pending, thread_id)
    if receipt is None:
        return {'accepted': False, 'status': 'awaiting_user_reply', 'confirmation_id': confirmation_id,
                'message': '未找到匹配的真实用户回复；请等待用户答复并让Codex写入消息记录，不要代填同意或改状态'}
    if receipt['accepted']:
        state = getattr(store, 'confirm_' + pending['phase'])(pending['revision'])
    pending.update(status='accepted' if receipt['accepted'] else 'declined', receipt=receipt,
                   completed_revision=state['revision'])
    save(pending)
    return {'accepted': receipt['accepted'], 'status': pending['status'], 'design': state,
            'receipt': {k: receipt[k] for k in ('thread_id', 'message_id', 'timestamp', 'role', 'line_sha256')}}
