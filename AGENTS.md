# AGENTS.md — Tutti AI Integration Contract

Any AI coding assistant can use Tutti to dispatch and supervise parallel background tasks.

## Quick Rules

1. Run `tutti status --json` first to inspect current slots, active/queued tasks, and repo paths.
2. Always use `--worktree` for concurrent code tasks so parallel agents never collide in the main working tree.
3. Include `## Verification` (or `## 验收`) and `## Delivery` (or `## 交付`) in every `task.md`.
4. Do not run `git worktree add` manually for Tutti tasks — let `tutti play ... --worktree` enqueue and let `tutti-queue` build worktrees under its concurrency cap and memory watermark.
5. After reviewing a task's `result.md`, run `tutti merge <name> --from <seat>` to cherry-pick commits cleanly onto the configured main branch.
6. Run `tutti archive --all` and `tutti gc --dry-run` periodically to keep task directories and merged worktrees clean.

See [docs/AI-GUIDE.md](docs/AI-GUIDE.md) and [skills/tutti/SKILL.md](skills/tutti/SKILL.md) for full details.
