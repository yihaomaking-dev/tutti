"""Gemini（Antigravity CLI `agy`）文稿道策略：仅限改动任务目录内的稿件与执行汇报/只读命令，不碰仓库、不提交。"""
import json
from pathlib import Path


def command(model, task, base):
    t = str(Path(task).resolve())
    allow = [
        'command(tutti report *)', 'command(cx-report *)', 'command(ls *)', 'command(ls)',
        'command(pwd)', 'command(wc *)', f'write_file({t}/**)', f'edit_file({t}/**)',
        'generate_image', 'generate_image(*)', f'view_file({t}/**)',
    ]
    settings = {'permissions': {'allow': allow}}
    return [
        base + '/gemini-run', '--model', model, '--output-format', 'stream-json',
        '--print-timeout', '0s', '--settings', json.dumps(settings, ensure_ascii=False, separators=(',', ':')),
    ]
