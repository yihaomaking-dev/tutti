# Tutti Architecture

## Core Design Principles

1. **Filesystem as State Machine**: Every task is a self-contained directory `$TUTTI_HOME/<name>/` (`meta.json`, `task.md`, `brief.md`, `progress.log`, `full.log`, `result.md`, `queued`, `exit`). Zero database servers, zero third-party Python dependencies.
2. **Short Locks, Async Worktree Creation**:
   - `_dispatch.lock` only guards duplicate checks, lane exclusivity, slot inspection, and atomic directory + `queued` creation (~30 ms).
   - `git worktree add` runs outside `_dispatch.lock` inside `tutti-queue`'s worker pool (`max_builders=3`, with automatic retry on Git ref-lock contention).
3. **Slot Caps + Memory Watermark**:
   - Enforces per-lane caps (`max_code`, `max_docs`, `max_ops`) and a global cap (`max_total`).
   - Checks available OS memory (`vm_stat` on macOS, `/proc/meminfo` on Linux) before dequeuing; throttles automatically below `min_free_mem_mb` while preserving `min_floor_tasks` forward progress.
4. **High-Performance TUI (`cx`)**:
   - Dedicated `read_meta()` fast-path slices past large historical `baseline` blocks via head/tail seek.
   - Bounded LRU file cache (`OrderedDict`, 4096 entries) eliminates cache thrashing.
   - Ended tasks are cached by file `(mtime_ns, size, ino)` signature; `Meter` log streaming runs only on active tasks.
5. **Safe Garbage Collection (`tutti-gc`)**:
   - `tutti archive` moves finished tasks under `_dispatch.lock` after verifying `tmux` state.
   - `tutti gc` compacts bloated `meta.json` losslessly, removes only clean worktrees whose branch is an ancestor of `main_branch` (using non-forced `git worktree remove` and lowercase `git branch -d`), and trims only heavy disposable binaries/media from old archives while preserving all core text/audit records.
