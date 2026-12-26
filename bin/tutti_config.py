#!/usr/bin/env python3
"""Tutti 统一配置加载模块（零第三方依赖）。

优先级（由高到低）：
1. 环境变量（TUTTI_* / CX_*）
2. 当前 Git 仓库根目录下的 .tutti.json（项目级约定）
3. 用户全局配置 ~/.tutti/config.json
4. 通用默认值（自动识别当前 Git 仓库与默认主分支，开箱即用）
"""
import getpass
import json
import os
from pathlib import Path
import subprocess

BASE = Path(__file__).resolve().parent


def _read_json(path):
    try:
        data = json.loads(Path(path).read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _git_out(cwd, *args):
    try:
        p = subprocess.run(['git', '-C', str(cwd), *args], capture_output=True, text=True, timeout=3)
        return p.stdout.strip() if p.returncode == 0 else ''
    except (OSError, subprocess.TimeoutExpired):
        return ''


def detect_repo_root(start=None):
    cwd = Path(start or os.getcwd()).expanduser().resolve()
    top = _git_out(cwd, 'rev-parse', '--show-toplevel')
    return Path(top).resolve() if top else cwd


def detect_default_branch(work):
    sym = _git_out(work, 'symbolic-ref', '--short', 'refs/remotes/origin/HEAD')
    if sym and '/' in sym:
        return sym.split('/', 1)[1]
    cur = _git_out(work, 'branch', '--show-current')
    if cur:
        return cur
    for cand in ('main', 'master', 'dev'):
        if _git_out(work, 'rev-parse', '--verify', '--quiet', 'refs/heads/' + cand):
            return cand
    return 'main'


def detect_user_name(work):
    name = _git_out(work, 'config', 'user.name')
    return name or getpass.getuser() or 'user'


def load():
    """返回当前生效的完整配置字典（Path 对象与通用选项）。"""
    global_dir = Path(os.environ.get('TUTTI_BUS') or (Path.home() / '.tutti')).expanduser().resolve()
    global_cfg = _read_json(global_dir / 'config.json')

    work_raw = os.environ.get('TUTTI_WORK') or global_cfg.get('work')
    work = Path(work_raw).expanduser().resolve() if work_raw else detect_repo_root()
    proj_cfg = _read_json(work / '.tutti.json')

    merged = {}
    merged.update(global_cfg)
    merged.update(proj_cfg)

    bus = Path(os.environ.get('TUTTI_BUS') or merged.get('bus') or global_dir).expanduser().resolve()
    home = Path(os.environ.get('TUTTI_HOME') or os.environ.get('CX_HOME') or merged.get('home') or (bus / 'tasks')).expanduser().resolve()
    trees = Path(os.environ.get('TUTTI_TREES') or merged.get('trees') or (bus / 'worktrees')).expanduser().resolve()
    rules = Path(os.environ.get('TUTTI_RULES') or merged.get('rules') or (bus / 'rules')).expanduser().resolve()
    tasks_inbox = Path(os.environ.get('CX_TASKS') or merged.get('task_templates_dir') or (bus / 'drafts')).expanduser().resolve()
    bridge_raw = os.environ.get('TUTTI_BRIDGE_DIR') or merged.get('bridge_dir') or ''
    bridge_dir = Path(bridge_raw).expanduser().resolve() if bridge_raw else (bus / 'bridge-bus')

    user_name = detect_user_name(work)
    owner = (os.environ.get('TUTTI_FROM') or merged.get('owner') or user_name).strip()
    author_prefix = (os.environ.get('TUTTI_AUTHOR') or merged.get('git_author_prefix') or user_name).strip()
    main_branch = (os.environ.get('TUTTI_MAIN_BRANCH') or merged.get('main_branch') or detect_default_branch(work)).strip()

    share_symlinks = merged.get('share_symlinks')
    if not isinstance(share_symlinks, list):
        share_symlinks = []

    migrations_dir = str(merged.get('migrations_dir') or '').strip()
    check_cmd = merged.get('check_cmd') or ''
    if isinstance(check_cmd, str):
        check_cmd = check_cmd.strip()
    notify_cmd = str(merged.get('notify_cmd') or '').strip()
    extra_instructions = str(merged.get('extra_instructions') or '').strip()

    require_why = merged.get('require_why_models')
    if not isinstance(require_why, list):
        require_why = []

    blocked_models = merged.get('blocked_models')
    if not isinstance(blocked_models, dict):
        blocked_models = {}

    return {
        'base': BASE,
        'bus': bus,
        'home': home,
        'work': work,
        'trees': trees,
        'rules': rules,
        'tasks_dir': tasks_inbox,
        'bridge_dir': bridge_dir,
        'owner': owner,
        'author_prefix': author_prefix,
        'main_branch': main_branch,
        'share_symlinks': share_symlinks,
        'migrations_dir': migrations_dir,
        'check_cmd': check_cmd,
        'notify_cmd': notify_cmd,
        'extra_instructions': extra_instructions,
        'require_why_models': require_why,
        'blocked_models': blocked_models,
        'ultra_planner_model': str(merged.get('ultra_planner_model') or 'gpt-5-codex'),
        'ultra_worker_models': merged.get('ultra_worker_models') if isinstance(merged.get('ultra_worker_models'), dict) else {'primary': 'gpt-5-codex', 'fast': 'gpt-5-codex-mini'},
        'raw': merged,
    }
