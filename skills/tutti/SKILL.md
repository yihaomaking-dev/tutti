---
name: tutti
description: Orchestrate concurrent background AI coding and document-editing tasks in isolated Git worktrees and tmux sessions with built-in concurrency queueing, memory watermarks, merging, and cleanup. Use whenever the user asks to dispatch parallel tasks with Tutti, monitor or wait on Tutti jobs, inspect or tune the Tutti queue, merge finished worktree branches, or archive/GC completed tasks.
---

# Tutti Multi-Agent Orchestrator Skill

Use this skill when delegating, monitoring, merging, or maintaining parallel background AI tasks through the `tutti` CLI.

## 1. Orient First

Run one quick machine-readable check before dispatching or inspecting tasks:

```bash
tutti status --json
```

For a condensed CLI reminder at any time:

```bash
tutti guide
```

## 2. Writing a Valid Task Spec (`task.md`)

Every task file MUST include:
- A clear goal and scope
- A `## 验收` (or `## Verification`) section with executable checks
- A `## 交付` (or `## Delivery`) section specifying `result.md` (<= 10 lines) and deliverables
- Explicit file paths (never vague references); declare newly created files on standalone lines `新建：path/to/new_file`

Never place secrets, credentials, private keys, or sensitive production data into task specs or staged files.

## 3. Dispatching Tasks

### Code Lane (Isolated Git Worktree — Safe for High Concurrency)
```bash
tutti play <task-name> <task.md> --worktree [--engine codex|claude] [--title "short summary"] [--from <seat>] [--priority 0]
```
- Task names must match `[a-z0-9][a-z0-9-]*`.
- You can dispatch 10–100+ `--worktree` tasks in one burst: `cx-run` enqueues in milliseconds and `tutti-queue` creates worktrees in parallel outside the dispatch lock while enforcing slot caps and available-memory watermarks.

### Docs Lane (Isolated Task Dir — No Repo Writes)
```bash
tutti play <task-name> <task.md> --engine gemini --stage <file1> [--stage <file2>...] [--title "short summary"]
```
- Edits only staged copies inside `$TUTTI_HOME/<task-name>/`; never touches Git.

### Ops Lane (Explicit Authorization Only)
```bash
tutti play <task-name> <task.md> --full [--from <seat>]
```
- Must include rollback instructions; mutually exclusive with `--worktree`.

## 4. Monitoring, Waiting, and Merging

```bash
tutti queue                         # Inspect slot usage, free memory watermark, and waiting items
tutti queue config --max-code 10    # Hot-tune concurrency caps without restarting
tutti queue pause / resume          # Pause or resume dequeuing
tutti queue cancel <name> | --all   # Cancel queued tasks before launch
tutti wait <name...> --from <seat>  # Block until queued/running tasks finish and print result.md
tutti watch <name>                  # Stream live progress of one task
tutti take <name> --from <seat>     # Claim ownership of a completed task
tutti merge <name> --from <seat>    # Cherry-pick worktree branch into main branch & clean worktree
```

## 5. Archiving & Safe Cleanup

```bash
tutti archive --all [--older-than 24] [--dry-run]
tutti gc --dry-run                  # Preview space recovery (meta compaction, clean merged worktrees, >30d heavy archive files)
tutti gc                            # Execute safe cleanup (never touches running/queued tasks, dirty trees, or unmerged branches)
```
