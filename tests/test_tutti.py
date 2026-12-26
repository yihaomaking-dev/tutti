#!/usr/bin/env python3
"""Tutti 端到端自测套件（使用临时隔离目录与临时 Git 仓库，不碰用户真实数据）。"""
import concurrent.futures
import json
import os
from pathlib import Path
import py_compile
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parent.parent
BIN = ROOT / 'bin'


def run(cmd, env=None, cwd=None, timeout=30):
    return subprocess.run(cmd, env=env, cwd=cwd, capture_output=True, text=True, timeout=timeout)


def test_syntax():
    py_files = [
        BIN / 'tutti', BIN / 'cx', BIN / 'cx-run', BIN / 'tutti-queue',
        BIN / 'tutti-gc', BIN / 'tutti-own', BIN / 'tutti-ultra',
        BIN / 'tutti-bridge', BIN / 'tutti_config.py', BIN / 'tutti_policy.py',
        BIN / 'gemini_policy.py', BIN / 'claude_policy.py', BIN / 'gemini-run',
    ]
    for p in py_files:
        py_compile.compile(str(p), doraise=True)
    print(f'[PASS] syntax check ({len(py_files)} scripts)')


def test_end_to_end():
    tmp = Path(tempfile.mkdtemp(prefix='tutti-selftest-'))
    try:
        repo = tmp / 'repo'
        bus = tmp / 'bus'
        repo.mkdir()
        bus.mkdir()

        # 初始化独立测试 Git 仓库
        assert run(['git', 'init', '-b', 'main'], cwd=repo).returncode == 0
        assert run(['git', 'config', 'user.name', 'Test User'], cwd=repo).returncode == 0
        assert run(['git', 'config', 'user.email', 'test@example.com'], cwd=repo).returncode == 0
        (repo / 'README.md').write_text('# Demo Repo\n', encoding='utf-8')
        assert run(['git', 'add', 'README.md'], cwd=repo).returncode == 0
        assert run(['git', 'commit', '-m', 'init'], cwd=repo).returncode == 0

        env = os.environ.copy()
        env['TUTTI_WORK'] = str(repo)
        env['TUTTI_BUS'] = str(bus)
        env['TUTTI_HOME'] = str(bus / 'tasks')
        env['TUTTI_TREES'] = str(bus / 'worktrees')
        env['TUTTI_RULES'] = str(ROOT / 'rules')
        env['PATH'] = str(BIN) + ':' + env.get('PATH', '')

        # 1. tutti guide & tutti status --json
        g = run([str(BIN / 'tutti'), 'guide'], env=env)
        assert g.returncode == 0 and 'tutti status --json' in g.stdout
        st = run([str(BIN / 'tutti'), 'status', '--json'], env=env)
        assert st.returncode == 0
        st_obj = json.loads(st.stdout)
        assert st_obj['main_branch'] == 'main' and st_obj['counts']['total'] == 0
        print('[PASS] tutti guide & tutti status --json')

        # 2. cx-run --worktree --dry-run
        task_md = tmp / 'task.md'
        task_md.write_text('# Demo Task\n种类：fix\n\n## 验收\n检查 `README.md`\n\n## 交付\n写入 `result.md`\n', encoding='utf-8')
        dr = run([str(BIN / 'cx-run'), 'demo-dry', str(task_md), '--worktree', '--dry-run'], env=env)
        assert dr.returncode == 0, dr.stderr
        assert not (bus / 'tasks' / 'demo-dry').exists()
        print('[PASS] cx-run --worktree --dry-run')

        # 3. 20-task real tmux queue drain with max_code=4 cap
        home = bus / 'tasks'
        home.mkdir(parents=True, exist_ok=True)
        for i in range(1, 21):
            name = f'selftest-{i:02d}'
            d = home / name
            d.mkdir()
            meta = {
                'engine': 'codex', 'model': 'gpt-5-codex', 'effort': 'medium', 'tier': 'standard',
                'sandbox': 'workspace', 'lane': 'code', 'started': time.strftime('%Y-%m-%dT%H:%M:%S+08:00'),
                'worktree': False, 'title': f'自测任务 {i:02d}', 'owner': 'tester', 'task_name': name, 'task_id': name,
            }
            (d / 'meta.json').write_text(json.dumps(meta, ensure_ascii=False))
            (d / 'task.md').write_text(f'# Task {i}\n')
            (d / 'prompt.md').write_text('ok\n')
            (d / 'full.log').touch()
            (d / 'progress.log').write_text(time.strftime('%m-%d %H:%M:%S') + '  0%  排队中\n')
            spec = {
                'name': name, 'lane': 'code', 'engine': 'codex', 'worktree': False, 'ultra': False,
                'parent': '', 'base': '', 'branch': '', 'tree': str(d),
                'cmd': ['/bin/sh', '-c', 'sleep 0.25'], 'force': True, 'priority': 0, 'enqueued_at': time.time(),
            }
            (d / 'queued').write_text(json.dumps(spec))

        qenv = dict(env, TUTTI_MAX_CODE='4', TUTTI_MAX_TOTAL='4', TUTTI_MIN_FREE_MEM_MB='0')
        p = subprocess.Popen([str(BIN / 'tutti-queue'), 'drain'], env=qenv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        peak = 0
        t0 = time.perf_counter()
        while p.poll() is None:
            s = run(['tmux', 'list-sessions', '-F', '#{session_name}'])
            cur = sum(1 for ln in s.stdout.splitlines() if ln.startswith('cx-selftest-')) if s.returncode == 0 else 0
            peak = max(peak, cur)
            time.sleep(0.1)
            assert time.perf_counter() - t0 < 25, 'queue drain timed out'
        assert p.returncode == 0
        deadline = time.perf_counter() + 5
        while time.perf_counter() < deadline:
            if sum(1 for i in range(1, 21) if (home / f'selftest-{i:02d}' / 'exit').is_file()) == 20:
                break
            time.sleep(0.1)
        ok_n = sum(1 for i in range(1, 21) if (home / f'selftest-{i:02d}' / 'exit').read_text().strip() == '0')
        assert ok_n == 20 and peak <= 4, f'ok={ok_n}, peak={peak}'
        print(f'[PASS] 20-task real tmux queue drain (peak={peak}, cap=4, exit0=20/20)')

        # 4. tutti archive --all & tutti gc --dry-run
        ar = run([str(BIN / 'tutti'), 'archive', '--all'], env=env)
        assert ar.returncode == 0 and '已归档 20 件' in ar.stdout, ar.stdout + ar.stderr
        gc = run([str(BIN / 'tutti'), 'gc', '--dry-run'], env=env)
        assert gc.returncode == 0, gc.stderr
        print('[PASS] tutti archive --all & tutti gc --dry-run')
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    test_syntax()
    test_end_to_end()
    print('ALL TESTS PASSED.')
