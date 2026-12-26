"""Claude Code CLI 后台执行策略包装。"""


def command(base_cmd, model, work, task_dir, bin_dir):
    return list(base_cmd) + [
        '--model', model,
        '--output-format', 'stream-json',
        '--verbose',
        '--add-dir', str(task_dir),
    ]
