# Tutti AI Guide

这份指南面向各类 AI Agent（Claude Code、Codex、Antigravity、Cursor、Gemini CLI 等），描述调用 Tutti 的最小结构化契约。

## 1. 探测与状态读取

```bash
tutti status --json
```

返回字段说明：
- `work` / `home` / `main_branch`：当前生效的仓库根目录、任务根目录与主分支。
- `limits`：`max_code`、`max_docs`、`max_ops`、`max_total`、`min_free_mem_mb`、`max_builders`。
- `active` / `counts`：各道在跑数量、排队数量与已结束数量。
- `tasks`：每件任务的 `name`、`state`（`running` / `queued` / `done` / `failed` / `stopped` / `interrupted`）、`exit_code`、`engine`、`model`、`lane`、`owner`、`title`、`started`。

## 2. 批量并发派活

直接连调 `tutti play` 即可提交 10~100+ 任务，无需在外部写串行等待或手工 `sleep`：

```bash
tutti play task-01 req-01.md --worktree --title "模块 A 实现" --from planner
tutti play task-02 req-02.md --worktree --title "模块 B 实现" --from planner --priority 5
```

- 合法任务名：`^[a-z0-9][a-z0-9-]*$`。
- `--dry-run`：仅跑静态自检并打印完整注入提示词与元信息，不建目录、不建工作树、不启动模型。
- 任务执行产物约定落在 `$TUTTI_HOME/<name>/`：
  - `brief.md`：任务摘要与步骤清单
  - `progress.log`：实时进度汇报（`tutti report <name> "40% [2/5] ..."`）
  - `result.md`：十行以内最终结论（第一行写清成没成、验证命令与退出码、没验项）
  - `commit-msg.md` + `commit-files.txt`：代码道任务代办提交契约
  - `exit`：真实退出码（`0` 成功、`200` 手动停止/取消排队、`201` 启动失败）

## 3. 等待、合并与维护

```bash
tutti wait task-01 task-02 --from planner
tutti take task-01 --from planner
tutti merge task-01 --from planner
tutti queue pause / resume / cancel <name> / config --max-code 8
tutti archive --all
tutti gc --dry-run
```
