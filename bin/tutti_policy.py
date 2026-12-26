#!/usr/bin/env python3
"""任务台共同规则：所有旧入口共用；仅用标准库。"""
import argparse
import contextlib
import datetime as dt
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import statistics
import subprocess
import sys
import uuid
import tutti_config

CFG = tutti_config.load()
BASE = CFG['base']
HOME = CFG['home']
BUS = CFG['bus']
WORK = CFG['work']
RULES = CFG['rules']
MIGRATIONS_DIR = CFG['migrations_dir']
CHECK_CMD = CFG['check_cmd']
NOTIFY_CMD = CFG['notify_cmd']
KINDS = ('fix', 'feature', 'mock', 'data', 'hotfix')
ENV_NAMES = {'worktree': '独立工作树', 'remote': '远端/联调环境', 'local': '本机主树'}

def now():
    return dt.datetime.now().astimezone().isoformat(timespec='seconds')

def atomic(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name('.'+path.name+'.'+uuid.uuid4().hex)
    try:
        with tmp.open('x', encoding='utf-8') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()

def write_json(path, data):
    atomic(path, json.dumps(data, ensure_ascii=False, indent=2)+'\n')

def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text())
    except FileNotFoundError:
        if default is not None:
            return default
        raise

@contextlib.contextmanager
def locked(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a+') as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield

_RULE_ALIASES = {
    'rules.md': ('rules.md', '铁律.md'),
    'lint.json': ('lint.json', '需求自检.json'),
    'known-reds.json': ('known-reds.json', '已知红项.json'),
}

def rule_file(name):
    names = _RULE_ALIASES.get(name, (name,))
    for cand in names:
        p = RULES / cand
        if p.exists():
            return p
    for root in (BASE / 'rules', BASE.parent / 'rules'):
        for cand in names:
            p = root / cand
            if p.exists():
                return p
    return RULES / names[0]

def git(*args, cwd=WORK):
    p = subprocess.run(['git','-C',str(cwd),*args], capture_output=True, text=True)
    if p.returncode:
        raise ValueError('Git 只读查询失败：'+' '.join(args[:2])+'：'+p.stderr.strip())
    return p.stdout

def valid_name(name):
    if not re.fullmatch('[a-z0-9][a-z0-9-]*', name):
        raise ValueError('任务名只许小写字母、数字、连字符')
    return name

STATUS_PROMPT_MAX_LINES = 60
_MIG_NUM_RE = re.compile(r'scripts/migrations/(\d+)[_-]')
_MIG_FILE_RE = re.compile(r'^(\d+)[_-]')
_END_LINE_RE = re.compile(r'^\d\d-\d\d \d\d:\d\d:\d\d\s+结束')

def _compact_status(raw_status, max_lines=STATUS_PROMPT_MAX_LINES):
    """保留全部已跟踪改动，限制未跟踪条目数量，避免上万个未跟踪文件撑爆 meta.json 与提示词。"""
    lines = [l for l in str(raw_status or '').splitlines() if l.strip()]
    if len(lines) <= max_lines:
        return '\n'.join(lines)
    tracked = [l for l in lines if not l.startswith('?? ')]
    untracked = [l for l in lines if l.startswith('?? ')]
    keep_untracked = max(10, max_lines - len(tracked))
    shown = tracked + untracked[:keep_untracked]
    omitted = len(untracked) - min(len(untracked), keep_untracked)
    if omitted > 0:
        shown.append(f'...（其余 {omitted} 条未跟踪目录/文件已省略；共 {len(lines)} 条工作区差异）')
    return '\n'.join(shown)

def facts(base=None):
    head = git('rev-parse','HEAD').strip()
    chosen = head if not base else git('rev-parse','--verify','--end-of-options',base+'^{commit}').strip()
    raw_status = git('-c','core.quotepath=false','status','--short','--untracked-files=normal')
    dirty_tracked = sorted(set(filter(None, git('diff','--name-only','-z','HEAD').split('\0'))))
    lines = raw_status.splitlines()
    untracked_entries = sum(1 for l in lines if l.startswith('?? '))
    return dict(work=str(WORK), head=head, base=chosen, branch=git('branch','--show-current').strip(),
                status=_compact_status(raw_status),
                status_sha256=hashlib.sha256(raw_status.encode('utf-8')).hexdigest(),
                status_total=len(lines),
                untracked_entries=untracked_entries,
                dirty=dirty_tracked,
                captured=now())

def _dirty_refs(refs):
    """按需只查本次需求显式引用的路径是否未提交/未跟踪，无需枚举全仓未跟踪文件。"""
    if not refs:
        return set()
    p = subprocess.run(
        ['git', '-C', str(WORK), '-c', 'core.quotepath=false', 'status',
         '--porcelain', '--untracked-files=all', '-z', '--', *refs],
        capture_output=True, text=True,
    )
    if p.returncode:
        return set()
    dirty = set()
    tokens = p.stdout.split('\0')
    i = 0
    while i < len(tokens):
        entry = tokens[i]
        i += 1
        if len(entry) < 4:
            continue
        xy, path = entry[:2], entry[3:]
        dirty.add(path)
        if xy[0] in ('R', 'C') or xy[1] in ('R', 'C'):
            if i < len(tokens):
                dirty.add(tokens[i])
                i += 1
    return dirty

def references(body, config):
    """显式路径：反引号、Markdown 链接、已知仓库根裸路径。新建产物用独占行“新建：路径”。"""
    roots = '|'.join(re.escape(x) for x in config['reference_roots'])
    candidates = re.findall(r'`([^`\n]+)`', body)
    candidates += re.findall(r'\]\(([^)\n]+)\)', body)
    candidates += re.findall(r'(?<![\w/])([A-Za-z_][A-Za-z0-9_.-]*\.(?:md|py|js|json|html|css|sql|sh|yaml|yml))(?![\w/])', body)
    candidates += re.findall(r'(?<![\w/])(?:'+roots+r')/[^\s`，。；：、（）()\[\]<>]+', body)
    new = set(re.findall(r'^新建[：:]\s*`?([^`\s]+)`?\s*$', body, re.M))
    refs = set()
    for raw in candidates:
        raw = raw.strip().strip('<>')
        raw = re.sub(r'(?::\d+(?:-\d+)?|#.*)$','',raw)
        if raw in new or re.search(r'\s|[*?{}]|://',raw):
            continue
        p = Path(raw).expanduser()
        if p.is_absolute():
            try:
                raw = str(p.relative_to(WORK))
            except ValueError:
                continue
        else:
            raw = raw.removeprefix('./')
        if not (raw.split('/')[0] in config['reference_roots'] or re.fullmatch(r'[^/]+\.(?:md|py|js|json|html|css|sql|sh|yaml|yml|txt)',raw) or raw in ('Makefile','AGENTS.md','CLAUDE.md')):
            continue
        if raw in ('result.md','brief.md','commit-msg.md','commit-files.txt','progress.log','meta.json','full.log'):
            continue  # 工具交付契约文件，不属于仓库引用
        if '..' in Path(raw).parts:
            refs.add(raw)
        elif not raw.endswith('/'):
            refs.add(raw)
    return sorted(refs)

def lint(body, meta, name, snapshot, skip=False):
    config = read_json(rule_file('lint.json'))
    body = re.sub(r'<!--.*?-->', '', body, flags=re.S)
    rows = []
    for r in config['checks']:
        if r.get('lane') and r['lane'] != meta['lane']:
            continue
        messages = []
        if r.get('builtin') == 'duplicate':
            if (HOME/name).exists():
                messages = [r['message']+'：'+name]
        elif r.get('builtin') == 'references':
            refs = [ref for ref in references(body, config) if ref not in meta.get('staged', ())]
            valid_refs = [ref for ref in refs if '..' not in Path(ref).parts and (WORK/ref).exists()]
            dirty_set = set(snapshot.get('dirty') or ()) | _dirty_refs(valid_refs)
            for ref in refs:
                p = WORK/ref
                if '..' in Path(ref).parts or not p.exists():
                    messages.append('引用的仓库文件不存在：'+ref)
                elif ref in dirty_set or any(x.startswith(ref.rstrip('/')+'/') for x in dirty_set):
                    messages.append('引用了未提交的仓库文件：'+ref)
                else:
                    exists = subprocess.run(['git','-C',str(WORK),'cat-file','-e',snapshot['base']+':'+ref],capture_output=True)
                    if exists.returncode:
                        messages.append('引用文件不在派工提交里：'+ref)
        elif r.get('builtin') == 'template':
            if '待填写。' in body:
                messages = [r['message']]
        elif ('missing' in r and not re.search(r['missing'], body)) or ('pattern' in r and re.search(r['pattern'],body) and not (r.get('unless') and re.search(r['unless'],body))):
            messages = [r['message']]
        rows += [dict(id=r['id'], level=r['level'], message=m) for m in messages]
    return dict(at=now(), skipped=skip, results=rows, rules_sha256=hashlib.sha256(rule_file('lint.json').read_bytes()).hexdigest())

def preflight(a, body, meta):
    require_why = [x.lower() for x in CFG.get('require_why_models', ())]
    if any(tok in meta['model'].lower() for tok in require_why) and not (a.why or '').strip():
        raise ValueError(f'指定模型 {meta["model"]} 必须带 --why "一句理由"。')
    meta['why'] = (a.why or '').strip()
    kind = a.kind or next(iter(re.findall(r'^种类[：:]\s*(fix|feature|mock|data|hotfix)\s*$', body, re.M)), 'unknown')
    meta['kind'] = kind
    env = a.environment or ('worktree' if a.worktree else ('remote' if a.full else 'local'))
    meta['environment'] = env
    snap = facts(a.base)
    result = lint(body,meta,a.name,snap,a.no_lint)
    # 拒绝也留痕，不创建占用任务名的半截目录。
    audit = HOME/'_lint'/a.name/(dt.datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:8]+'.json')
    write_json(audit,result)
    for r in result['results']:
        print(('跳过自检：' if a.no_lint else '拦：' if r['level']=='block' else '提醒：')+r['message'])
    if a.no_lint:
        print('已记录 --no-lint；重名与模型策略仍是独立安全检查。')
    if (HOME/a.name).exists():
        raise ValueError('任务名重名：'+a.name)
    if not a.no_lint and any(r['level']=='block' for r in result['results']):
        raise ValueError('需求自检未通过；记录：'+str(audit))
    meta['baseline'] = snap
    meta['lint_skipped'] = a.no_lint
    return result

def _git_log_migration_numbers():
    """缓存 git log --all 扫出的迁移号；未配置 migrations_dir 时跳过。"""
    if not MIGRATIONS_DIR:
        return set()
    mig_prefix = MIGRATIONS_DIR.rstrip('/') + '/'
    refs_raw = git('for-each-ref', '--format=%(objectname)', 'refs/heads', 'refs/remotes', 'refs/tags')
    refs_sha = hashlib.sha256((mig_prefix + '\n' + refs_raw).encode('utf-8')).hexdigest()
    cache_path = RULES / '.migration-log-cache.json'
    try:
        cached = read_json(cache_path, None)
        if isinstance(cached, dict) and cached.get('refs_sha') == refs_sha and isinstance(cached.get('numbers'), list):
            return {int(x) for x in cached['numbers']}
    except (OSError, ValueError, TypeError):
        pass
    paths = git('log', '--all', '--format=', '--name-only', '--', mig_prefix)
    pat = re.compile(re.escape(mig_prefix) + r'(\d+)[_-]')
    nums = sorted({int(n) for n in pat.findall(paths)})
    try:
        write_json(cache_path, dict(refs_sha=refs_sha, numbers=nums, updated=now()))
    except OSError:
        pass
    return set(nums)

def migration_numbers():
    if not MIGRATIONS_DIR:
        return set()
    nums = _git_log_migration_numbers()
    roots = [WORK]
    for line in git('worktree', 'list', '--porcelain').splitlines():
        if line.startswith('worktree '):
            roots.append(Path(line[9:]))
    seen = set()
    for root in roots:
        key = str(root)
        if key in seen:
            continue
        seen.add(key)
        mig_dir = root / MIGRATIONS_DIR
        try:
            with os.scandir(mig_dir) as it:
                for entry in it:
                    m = _MIG_FILE_RE.match(entry.name)
                    if m:
                        nums.add(int(m.group(1)))
        except OSError:
            continue
    return nums

def reserve(name, tree, dry=False, task_id=None):
    if not MIGRATIONS_DIR:
        return None
    with locked(RULES / '.migration.lock'):
        p = RULES / 'migration-reservations.json'
        data = read_json(p, {})
        nums = migration_numbers()
        active = {int(v['number']) for v in data.values() if v['state'] in ('reserved', 'used')}
        number = max(nums | {0}) + 1
        while number in active:
            number += 1
        if not dry:
            data[str(HOME / name)] = dict(number=number, state='reserved', task=name, tree=str(tree), task_id=task_id, at=now())
            write_json(p, data)
        return dict(latest=max(nums | {0}), reserved=number, dry_run=dry)

def rule_prompt(meta):
    all_rules = rule_file('rules.md').read_text(encoding='utf-8')
    sections = re.split(r'^# ', all_rules, flags=re.M)
    titles = ('所有任务', '运维道' if meta['lane'] == 'ops' else '代码道')
    selected = '\n'.join('# ' + s for s in sections if s.split('\n', 1)[0] in titles)
    if meta['lane'] == 'docs':
        return '\n'.join('# ' + s for s in sections if s.split('\n', 1)[0] == '所有任务')
    snap = meta['baseline']
    reds = [r for r in read_json(rule_file('known-reds.json'), []) if r.get('environment') == meta['environment']]
    migration = meta.get('migration')
    status_text = _compact_status(snap.get('status') or '')
    mig_note = ''
    if migration:
        mig_note = f"\n迁移已占用最新号：{migration['latest']:04d}；本趟预留：{migration['reserved']:04d}。{'预演，不实际占号。' if migration['dry_run'] else '任务结束未使用自动释放。'}\n"
    env_label = ENV_NAMES.get(meta['environment'], meta['environment'])
    return selected + f'''\n# 派出现场（本机只读采集）
本机目录：{snap['work']}；分支：{snap['branch']}；HEAD：{snap['head']}；本次基线：{snap['base']}。
工作区差异：
{status_text or '无未提交改动'}
工作树从提交拉出，看不到主树未提交文件；不要覆盖或带走这些差异。{mig_note}
# 本次环境已知红项：{env_label}
{json.dumps(reds, ensure_ascii=False, indent=2) if reds else '本环境没有登记红项。'}
'''

def task_dirs():
    dirs = [d for d in HOME.iterdir() if d.is_dir() and not d.is_symlink() and not d.name.startswith('_')] if HOME.exists() else []
    if (HOME/'_archive').exists():
        dirs += [d for d in (HOME/'_archive').iterdir() if d.is_dir() and not d.is_symlink()]
    return dirs

def durations():
    """统计历史任务时长；按目录文件签名做持久化增量缓存，避免每次派活重读数百个归档目录。"""
    cache_path = HOME / '_durations_cache.json'
    try:
        raw_cache = json.loads(cache_path.read_text(encoding='utf-8'))
        cache = raw_cache.get('items', {}) if isinstance(raw_cache, dict) and raw_cache.get('v') == 1 else {}
    except (OSError, ValueError, TypeError):
        cache = {}
    new_cache = {}
    dirty = False
    rows = []
    rejected = 0
    for d in task_dirs():
        key = str(d)
        meta_p = d / 'meta.json'
        prog_p = d / 'progress.log'
        try:
            mst = meta_p.stat()
            pst = prog_p.stat()
        except OSError:
            continue
        sig = [mst.st_mtime_ns, mst.st_size, pst.st_mtime_ns, pst.st_size]
        hit = cache.get(key)
        if isinstance(hit, list) and len(hit) == 2 and hit[0] == sig:
            res = hit[1]
            new_cache[key] = hit
        else:
            dirty = True
            res = ['skip']
            try:
                m = read_meta_slim(meta_p)
                if m:
                    lines = prog_p.read_text(encoding='utf-8', errors='replace').splitlines()
                    end = next(x for x in reversed(lines) if _END_LINE_RE.match(x))
                    year = dt.datetime.fromisoformat(m['started']).year if m.get('started') else dt.datetime.fromtimestamp(pst.st_mtime).year
                    start = dt.datetime.strptime(str(year)+'-'+lines[0][:14], '%Y-%m-%d %H:%M:%S')
                    finish = dt.datetime.strptime(str(year)+'-'+end[:14], '%Y-%m-%d %H:%M:%S')
                    if finish < start and start.month == 12 and finish.month == 1:
                        finish = finish.replace(year=year+1)
                    minutes = (finish - start).total_seconds() / 60
                    if not 0 < minutes <= 120:
                        res = ['rej']
                    else:
                        lane = m.get('lane') or ('ops' if m.get('sandbox') == 'full' else 'code')
                        res = ['ok', lane, m.get('model', 'unknown'), m.get('kind', 'unknown'), round(minutes, 4)]
            except (OSError, ValueError, KeyError, StopIteration, IndexError, TypeError):
                res = ['skip']
            new_cache[key] = [sig, res]
        if res[0] == 'ok':
            rows.append(dict(lane=res[1], model=res[2], kind=res[3], minutes=res[4]))
        elif res[0] == 'rej':
            rejected += 1
    if dirty or len(new_cache) != len(cache):
        try:
            write_json(cache_path, dict(v=1, items=new_cache))
        except OSError:
            pass
    return rows, rejected

def summary(values):
    values=sorted(values)
    def pct(p):
        pos=(len(values)-1)*p
        lo=int(pos)
        return values[lo]+(values[min(lo+1,len(values)-1)]-values[lo])*(pos-lo)
    return dict(n=len(values),median=statistics.median(values),low=pct(.1),high=pct(.9))

def estimate(meta):
    rows,_=durations()
    same=[r for r in rows if r['lane']==meta['lane'] and r['model']==meta['model']]
    exact=[r for r in same if r['kind']==meta['kind']]
    values=exact or same
    if not values:
        return '预计时长：没有同道同模型历史，暂不能可靠估时。'
    s=summary([r['minutes'] for r in values])
    return '预计时长：中位约 %.1f 分，常见 %.1f–%.1f 分（%d 趟%s；非时限）。'%(s['median'],s['low'],s['high'],s['n'], '，同种类' if exact else '，按道与模型回退')

def read_meta_slim(path):
    """快速读取 meta.json，跳过超大 baseline 块；异常时回退完整解析。"""
    p = Path(path)
    try:
        sz = p.stat().st_size
    except OSError:
        return {}
    if sz > 65536:
        try:
            with p.open('rb') as f:
                head = f.read(16384).decode('utf-8', 'replace')
                f.seek(max(0, sz - 8192))
                tail = f.read(8192).decode('utf-8', 'replace')
            idx = head.find('\n  "baseline": {')
            if idx != -1:
                end = tail.rfind('\n  },')
                if end != -1:
                    parsed = json.loads(head[:idx] + tail[end + 5:])
                    if isinstance(parsed, dict):
                        return parsed
                else:
                    end2 = tail.rfind('\n  }\n}')
                    if end2 != -1:
                        comma = head.rfind(',', 0, idx)
                        if comma != -1:
                            parsed = json.loads(head[:comma] + '\n}')
                            if isinstance(parsed, dict):
                                return parsed
        except (OSError, ValueError):
            pass
    try:
        parsed = json.loads(p.read_text(encoding='utf-8', errors='replace'))
        return parsed if isinstance(parsed, dict) else {}
    except (OSError, ValueError):
        return {}

def finish_task(d):
    d=Path(d)
    m=read_meta_slim(d/'meta.json')  # 历史不完整任务仍应登记原文，不让一份坏元信息卡住整个列表。
    if MIGRATIONS_DIR:
        with locked(RULES / '.migration.lock'):
            p = RULES / 'migration-reservations.json'
            data = read_json(p, {})
            key = str(HOME / m.get('task_name', d.name))
            record = data.get(key)
            if record and record['state'] == 'reserved' and (not record.get('task_id') or record['task_id'] == m.get('task_id')):
                number = record['number']
                folder = Path(record['tree']) / MIGRATIONS_DIR
                used = any(re.match(r'^0*' + str(number) + r'[_-]', x.name) for x in folder.glob('*')) or number in migration_numbers()
                record.update(state='used' if used else 'released', finished=now())
                write_json(p, data)
    result=d/'result.md'
    if not result.exists():
        return
    lines=[line.strip() for line in result.read_text(errors='replace').splitlines() if re.search('没验|未验',line)]
    if not lines:
        return
    with locked(BUS/'rules/.unverified.lock'):
        path=BUS/'没验清单.json'
        entries=read_json(path,[])
        identity=m.get('task_id')
        if not identity:
            identity_file=d/'lifecycle-id'
            identity=identity_file.read_text().strip() if identity_file.exists() else uuid.uuid4().hex
            if not identity_file.exists(): atomic(identity_file,identity+'\n')
        known={e['key'] for e in entries}
        added=False
        for line in lines:
            key=hashlib.sha256((identity+'\0'+line).encode()).hexdigest()
            if key in known:
                continue
            entries.append(dict(id=max([e['id'] for e in entries] or [0])+1,key=key,task=m.get('task_name',d.name),date=now(),text=line,status='open'))
            known.add(key)
            added=True
        if added:
            write_json(path,entries)
            render_ledger(entries)

def render_ledger(entries):
    lines=['# 没验清单','', '编号保持不变；销账留原文与验证说明。','']
    for e in entries:
        lines += [f"- [{'x' if e['status']=='verified' else ' '}] {e['id']:04d} · {e['task']} · {e['date']} · {e['text']}"]
        if e['status']=='verified':
            lines.append('  验证：'+e['verified_at']+' · '+e['verification'])
    atomic(BUS/'没验清单.md','\n'.join(lines)+'\n')

def sweep():
    for d in task_dirs():
        if (d/'exit').exists():
            finish_task(d)

def pending_count():
    return sum(e['status']=='open' for e in read_json(BUS/'没验清单.json',[]))

def verified(number, explanation):
    if not explanation.strip():
        raise ValueError('必须写怎么验的')
    with locked(BUS/'rules/.unverified.lock'):
        p=BUS/'没验清单.json'
        entries=read_json(p,[])
        row=next((e for e in entries if e['id']==number),None)
        if not row:
            raise ValueError('没有这个编号')
        if row['status']=='verified':
            raise ValueError('已经销账；原验证记录保持不变')
        row.update(status='verified',verification=explanation,verified_at=now())
        write_json(p,entries)
        render_ledger(entries)


def check_worker(d):
    d = Path(d)
    if not CHECK_CMD:
        return 0
    import shlex as _shlex
    cmd = CHECK_CMD if isinstance(CHECK_CMD, list) else _shlex.split(CHECK_CMD)
    with locked(HOME / '_post-merge-check.lock'):
        before = facts()
        record = dict(command=' '.join(cmd), cwd=str(WORK), start=now(), before=before, source_digest=source_digest())
        write_json(d / 'merge-check.json', record)
        with (d / 'merge-check.log').open('w') as log:
            try:
                code = subprocess.run(cmd, cwd=WORK, stdout=log, stderr=subprocess.STDOUT).returncode
            except OSError as e:
                log.write(str(e) + '\n')
                code = 127
        after = facts()
        text = (d / 'merge-check.log').read_text(errors='replace')
        text = re.sub(r'\x1b\[[0-9;]*m', '', text)
        failures = [x.strip() for x in text.splitlines() if re.search(r'✗|✘|❌|\bFAIL(?:ED)?\b|Error [1-9]|Traceback|Error:', x)]
        changed = before['head'] != after['head'] or before.get('status_sha256', before['status']) != after.get('status_sha256', after['status']) or source_digest() != record['source_digest']
        expected = read_json(d / 'merge.json', {}).get('head')
        verdict = '全绿' if code == 0 else '有红：' + ('；'.join(failures[:12]) or '未能解析项目，请看完整日志')
        if changed or (expected and expected != before['head']):
            verdict += '；检查对象有变化，没验到本次合并的稳定版本'
        record.update(end=now(), after=after, exit_code=code, failures=failures, verdict=verdict, expected_head=expected)
        write_json(d / 'merge-check.json', record)
        atomic(d / 'merge-check-result.md', verdict + '\n详情见 merge-check.json 与 merge-check.log。\n')
        with (d / 'progress.log').open('a') as f:
            f.write(dt.datetime.now().strftime('%m-%d %H:%M:%S') + '  合回复验' + ('全绿' if code == 0 and not changed and (not expected or expected == before['head']) else '有红或对象变化，见 merge-check-result.md') + '\n')
        if NOTIFY_CMD:
            bell = __import__('shutil').which(NOTIFY_CMD)
            if bell:
                subprocess.run([bell, '任务合回复验结束，' + ('全绿' if verdict == '全绿' else '有红或对象变化，请看任务目录')], capture_output=True)
    return code

def source_digest():
    # 不读取配置和业务数据；只对版本控制中的源码与差异对象取摘要。
    data = git('diff', 'HEAD', '--binary')
    for name in filter(None, git('ls-files', '--others', '--exclude-standard', '-z').split('\0')):
        path = WORK / name
        if path.is_file():
            st = path.stat()
            data += repr((name, st.st_size, st.st_mtime_ns))
    return hashlib.sha256(data.encode()).hexdigest()

def launch_check(d, previous):
    head = git('rev-parse', 'HEAD').strip()
    touched = git('diff', '--name-only', previous, head).splitlines()
    write_json(d / 'merge.json', dict(head=head, previous=previous, at=now(), files=touched))
    if CHECK_CMD:
        with (d / 'merge-check-launch.log').open('a') as out:
            p = subprocess.Popen([sys.executable, str(BASE / 'tutti_policy.py'), '_check', str(d)], stdin=subprocess.DEVNULL, stdout=out, stderr=out, start_new_session=True)
        atomic(d / 'merge-check.pid', str(p.pid) + '\n')
        print('主树后台复验已启动：' + str(d / 'merge-check-result.md'))
    if MIGRATIONS_DIR and any(x.startswith(MIGRATIONS_DIR.rstrip('/') + '/') for x in touched):
        print('含迁移文件：请确认数据库迁移已按项目流程执行后再重启服务；工具不自动迁移或重启。')


def cli(argv=None):
    p=argparse.ArgumentParser(description='任务台自动规矩')
    sub=p.add_subparsers(dest='action',required=True)
    n=sub.add_parser('new'); n.add_argument('name'); n.add_argument('--kind',choices=KINDS,required=True)
    sub.add_parser('stats')
    r=sub.add_parser('reds'); r.add_argument('operation',nargs='?',choices=['list','add','remove'],default='list'); r.add_argument('value',nargs='?'); r.add_argument('--reason',default='')
    sub.add_parser('unverified'); sub.add_parser('_count'); sub.add_parser('_sweep')
    v=sub.add_parser('verified'); v.add_argument('number',type=int); v.add_argument('explanation')
    for name in ('_finish','_check'):
        s=sub.add_parser(name); s.add_argument('directory')
    a=p.parse_args(argv)
    try:
        if a.action=='new':
            valid_name(a.name)
            folder=Path(os.environ.get('CX_TASKS') or BUS/'tasks'); folder.mkdir(parents=True,exist_ok=True)
            path=folder/(a.name+'-'+dt.datetime.now().strftime('%Y%m%d')+'.md')
            tips=[('为什么（谁提的、原话）','记录提出者和原话，区分事实、预测与取舍。'),('现象与真实数据','写复现步骤与必要证据；不要抄入密钥或敏感业务明细。'),('要做成什么样','写现象与验收，不写改哪个函数。'),('环境','写本机或目标环境、所需权限；运维道写是否重启及具体服务。'),('验收','列可执行检查、正反例；样稿施工提供样稿与实物并排对比图。'),('遇到这些情况','写清受阻时哪些部分继续；验不了的写没验与原因。运维道必须写回退办法。'),('不做的','明确业务与环境边界，文件范围按目标描述，不凭空缩死入口。'),('提交与交付','说明是否提交；结论十行内，第一行写成没成，日志与没验项留任务目录。')]
            extra={'fix':'描述问题修复前后的可观察差异。','feature':'说明前后端契约、业务状态与权限边界。','mock':'列样稿入口、尺寸来源及并排对比验收。','data':'只通过系统现成接口操作授权数据，先留底并写回退办法，不改代码。','hotfix':'仅提供需求骨架；明确本次生产授权、目标提交、重启及回退。'}[a.kind]
            with path.open('x') as f:
                f.write('# '+a.name+'\n种类：'+a.kind+'\n\n'+extra+'\n\n'+'\n\n'.join('## '+h+'\n<!-- '+t+' -->\n待填写。' for h,t in tips)+'\n')
            print(path)
        elif a.action=='stats':
            rows,excluded=durations(); groups={}
            for r in rows:
                groups.setdefault((r['lane'],r['model'],r['kind']),[]).append(r['minutes'])
            print('道 × 模型 × 种类 | 趟数 | 中位分钟 | 常见范围（第10–90百分位）')
            for key,values in sorted(groups.items()):
                s=summary(values); print(' × '.join(key)+' | %d | %.1f | %.1f–%.1f'%(s['n'],s['median'],s['low'],s['high']))
            for label,subset in [('运维道',[r for r in rows if r['lane']=='ops']),('代码道',[r for r in rows if r['lane']=='code']),('文稿道',[r for r in rows if r['lane']=='docs'])]:
                if subset: print(label+' 汇总：中位 %.1f 分（%d 趟）'%(statistics.median(r['minutes'] for r in subset),len(subset)))
            print('剔除非正时长或超过120分钟：%d 趟；缺结束行不计入。'%excluded)
        elif a.action=='reds':
            with locked(RULES/'.reds.lock'):
                path=RULES/'known-reds.json'; rows=read_json(rule_file('known-reds.json'),[])
                if a.operation=='add':
                    row=read_json(Path(a.value).expanduser())
                    required=('id','check','environment','signature','reason','registered_by','date','remove_when','condition','evidence')
                    if any(not isinstance(row.get(k),str) or not row[k].strip() for k in required) or row['environment'] not in ENV_NAMES:
                        raise ValueError('登记缺必填字段，详见说明；不得登记无首因的豁免')
                    if any(x['id']==row['id'] for x in rows): raise ValueError('红项编号已存在')
                    rows.append(row); write_json(path,rows)
                elif a.operation=='remove':
                    if not a.reason.strip(): raise ValueError('移除要带 --reason 复验依据')
                    row=next((x for x in rows if x['id']==a.value),None)
                    if row is None: raise ValueError('没有这个红项')
                    history=read_json(RULES/'红项变更.json',[]); history.append(dict(at=now(),removed=row,reason=a.reason)); write_json(RULES/'红项变更.json',history)
                    write_json(path,[x for x in rows if x['id']!=a.value])
                else: print(json.dumps(rows,ensure_ascii=False,indent=2))
        elif a.action in ('unverified','_count','_sweep'):
            sweep()
            if a.action=='unverified':
                for e in read_json(BUS/'没验清单.json',[]):
                    if e['status']=='open': print('%04d | %s | %s | %s'%(e['id'],e['task'],e['date'],e['text']))
            if a.action!='_sweep': print('还有 %d 条没验未销；查看：tutti unverified'%pending_count())
        elif a.action=='verified':
            sweep(); verified(a.number,a.explanation); print('已销账并保留验证说明')
        elif a.action=='_finish': finish_task(Path(a.directory))
        elif a.action=='_check': return check_worker(Path(a.directory))
        return 0
    except (OSError,ValueError,TypeError,KeyError) as e:
        print('任务台：'+str(e),file=sys.stderr); return 1

if __name__=='__main__':
    sys.exit(cli())
