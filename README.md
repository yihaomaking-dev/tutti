# Tutti

**Zero-dependency multi-agent terminal orchestrator for concurrent AI coding & docs tasks.**

Tutti（合奏）让你在同一台机器上用统一任务台并发编排多家 AI CLI（Codex、Claude Code、Gemini 等）：每个代码任务自动隔离在独立 Git worktree 与 `tmux` 会话中，内置并发排队池与内存水位保护，可一次性丢进 100+ 任务而不会卡死或超时。

![Tutti Dashboard](docs/images/tutti-dashboard.png)

## Core Use Cases / 核心应用场景

Tutti 不是又一个聊天客户端，而是给**已经重度使用多个 AI 命令行工具的开发者与指挥席**准备的本地并发编排台，最适合以下 5 类高频场景：

1. **大批量并行功能开发与 Bug 修复（一次丢入 10~100+ 任务）**
   - 把复杂需求拆成几十个独立子任务或缺陷单，一次性批量派发；每个任务自动隔离在专属 Git worktree 与分支中开发和自测，互不踩文件、不污染主工作区，完成后逐个审阅结论并用 `tutti merge` 干净合回主分支。
2. **多模型合奏分工（让最合适的模型做最擅长的事）**
   - 同一任务台统一调度多种 CLI：例如 Codex 跑独立工作树写代码与回归测试、Claude Code 负责核心实现、Gemini 文稿道（`--engine gemini --stage`）批量改文档、审文案、看图走查，各司其职又统一交付 `result.md`。
3. **批量页面走查、代码审查与文稿定稿（只改稿件、不碰代码库）**
   - 将几十组页面截图、设计对照图或待定稿文档拷贝进隔离任务目录并行审查，Agent 只能读写任务目录内的副本，绝不误改仓库，几分钟即可收回全部结构化挑刺清单与修改稿。
4. **多轮自治编排与无人值守批量作业（Ultra 模式 + 内存水位护航）**
   - 用 `--ultra` 让高层调度员按文件边界自动拆轮次、分派并发子任务并逐轮验证集成；借助并发槽位上限与系统可用内存水位保护，24 GB 内存的普通笔记本也能稳稳排空上百个任务，不会拖死系统。
5. **宿主机与隔离虚拟机零网络协作（可选 Bridge 文件信箱）**
   - 在无外网或防漏隔离的虚拟机内，不开放 SSH、不共享宿主机密钥，仅通过共享文件夹文件信箱即可安全调用宿主机上的多模型算力，并自动拉回脱敏后的产出文件与 `patch.diff`。

## Highlights

- **零第三方依赖**：纯 Python 3.9+ 标准库 + `git` + `tmux`，安装即用。
- **支持 100+ 任务批量并发排队**：内置 `tutti-queue` 调度池，毫秒入队、锁外并行创建 Git worktree、按槽位上限（代码道 / 文稿道 / 运维道 / 全局）和系统可用内存水位自动滚动放行，重启后磁盘持久化续排。
- **高性能交互式 TUI 任务台（`cx`）**：三态分组（运行中 / 排队中 / 已结束）、实时输出波形、LRU 缓存、数百任务下热轮询 < 20 ms。
- **三条隔离施工道**：
  - **代码道（`--worktree`）**：每个任务独立分支 + 独立工作树，任务结束后按白名单文件自动代办提交，`tutti merge` 安全拣选合回主分支。
  - **文稿道（`--engine gemini --stage`）**：只改任务目录里拷入的稿件，不碰仓库、不提交。
  - **运维道（`--full`）**：显式授权，默认互斥串行。
- **安全维护与空间回收**：`tutti archive --all` 批量归档，`tutti gc` 无损压缩大 `meta.json`、安全清理已合入且干净的工作树与超期重型附件（绝不碰脏工作区与未合入分支）。
- **AI 工具开箱即用**：内置 `tutti guide`、`tutti status --json` 以及跨工具标准技能 [skills/tutti/SKILL.md](skills/tutti/SKILL.md)，Claude Code / Codex / Antigravity / Cursor 等读到即可直接调用。

---

## Quick Start

### 1. 安装（macOS / Linux）

前置要求：Python 3.9+、`git`、`tmux`，以及至少一个已登录的 AI CLI（如 `codex`、`claude`、`agy`）。

```bash
git clone https://github.com/yihaomaking-dev/tutti.git
cd tutti
./install.sh
```

可选参数：

```bash
./install.sh --with-skill     # 同时安装通用 SKILL.md 到 Claude / Codex / Antigravity 技能目录
./install.sh --launchd        # (macOS) 注册 tutti-queue 为开机自启常驻后台服务
```

确保 `~/.local/bin` 已在 `PATH` 中，验证：

```bash
tutti --help
tutti status --json
```

### 2. 派活、排队与监控

```bash
# 生成标准化需求骨架
tutti new fix-login --kind fix

# 派一个独立工作树代码任务（毫秒入队，后台按槽位并行开树启动）
tutti play fix-login ~/.tutti/drafts/fix-login-*.md --worktree --title "修复登录校验"

# 派一个文稿道审改任务
tutti play polish-docs req.md --engine gemini --stage draft.md --title "文案定稿"

# 打开交互式 TUI 任务台
tutti

# 查看队列与并发槽位，或热调整上限（立即生效，无需重启）
tutti queue
tutti queue config --max-code 10 --max-total 24 --min-free-mem-mb 2048

# 等待完成、接手并合回主分支
tutti wait fix-login
tutti merge fix-login --from main-seat

# 批量归档与安全空间回收
tutti archive --all
tutti gc --dry-run
tutti gc
```

---

## Let Any AI Tool Use Tutti

任何支持终端命令的 AI 工具（Claude Code、Codex、Antigravity、Cursor、Gemini CLI、Aider 等）只需满足以下任意一条即可自动使用 Tutti：

1. 安装本仓库自带的通用技能文件：[skills/tutti/SKILL.md](skills/tutti/SKILL.md)（运行 `./install.sh --with-skill` 一键安装）。
2. 或在任意项目说明里加一句：`Use Tutti for parallel background tasks; run "tutti guide" and "tutti status --json" first.`

详细 AI 调用协议见 [AGENTS.md](AGENTS.md) 与 [docs/AI-GUIDE.md](docs/AI-GUIDE.md)。

---

## Configuration

Tutti 按以下优先级自动加载配置（**零配置即可在任意 Git 仓库开箱运行**）：

1. 环境变量：`TUTTI_WORK`、`TUTTI_HOME`、`TUTTI_TREES`、`TUTTI_RULES`、`TUTTI_MAIN_BRANCH`、`TUTTI_FROM`、`TUTTI_MAX_CODE` 等
2. 项目根目录 `.tutti.json`（参考 [examples/tutti.project.example.json](examples/tutti.project.example.json)）
3. 用户全局 `~/.tutti/config.json`
4. 自动检测当前 Git 仓库根目录、默认主分支与 `git config user.name`

引擎列表与模型映射可在 `~/.local/bin/engines.json` 自定义。规则模板位于 `~/.tutti/rules/`（`rules.md`、`lint.json`、`known-reds.json`、`concurrency.json`）。

---

## Development & Tests

```bash
python3 tests/test_tutti.py
```

Architecture & concurrency details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## License

[MIT](LICENSE)
