# VASP Agent Tutorial / 使用教程

> A step-by-step, copy-pasteable walkthrough for running VASP Agent with any agent
> backend, in any working directory.
> 一份可逐步复制粘贴的上手教程：如何用任意 agent 后端、在任意工作目录下运行 VASP Agent。
>
> Reference / 参考：[README.md](README.md)（English）· [README.zh.md](README.zh.md)（中文）

**Contents / 目录**

| # | English | 中文 |
| --- | --- | --- |
| 0 | [Before you start](#0-before-you-start--开始之前) | 开始之前 |
| 1 | [Install](#1-install--安装) | 安装 |
| 2 | [Configure the model endpoint](#2-configure-the-model-endpoint--配置模型端点) | 配置模型端点 |
| 3 | [First run](#3-first-run--第一次运行) | 第一次运行 |
| 4 | [Choose an agent backend](#4-choose-an-agent-backend--选择-agent-后端) | 选择 agent 后端 |
| 5 | [Move the working directory](#5-move-the-working-directory--切换工作目录) | 切换工作目录 |
| 6 | [Resume vs. start clean](#6-resume-vs-start-clean--恢复会话还是干净重开) | 恢复会话还是干净重开 |
| 7 | [Batch runs](#7-batch-runs--批处理) | 批处理 |
| 8 | [HPC layout](#8-hpc-layout--hpc-目录布局) | HPC 目录布局 |
| 9 | [Verify your setup](#9-verify-your-setup--自检清单) | 自检清单 |
| 10 | [Troubleshooting](#10-troubleshooting--排错) | 排错 |
| 11 | [Add your own backend](#11-add-your-own-backend--接入自己的后端) | 接入自己的后端 |

---

## 0. Before you start / 开始之前

**English** — You need Python 3.10, a VASP executable on `PATH` (or configured via
`.env`), and a licensed POTCAR library. POTCAR files are **not** shipped with this
repository. Model credentials live with the **backend agent**: a configured Claude
Code CLI or external agent CLI works with **no** API config in this project; only
the `openai` backend needs an OpenAI-compatible API key here.

**中文** — 你需要 Python 3.10、一个在 `PATH` 上（或通过 `.env` 配置）的 VASP 可执行文件，以及一份已授权的 POTCAR 库。POTCAR **不随仓库分发**。模型凭证跟着**后端 agent** 走：配置好的 Claude Code CLI 或外部 agent CLI 在本项目里**零** API 配置即可运行；只有 `openai` 后端才需要在本项目里提供 OpenAI 兼容的 API key。

```text
python >= 3.10   |   vasp_std on PATH   |   PMG_VASP_PSP_DIR   |   model credentials
```

---

## 1. Install / 安装

**English** — Create an isolated environment and install dependencies. `claude-agent-sdk`
is only needed for the default backend but is fine to install everywhere; the generic
backends never import it.

**中文** — 建一个独立环境并安装依赖。`claude-agent-sdk` 只有默认后端才需要，全装上也没坏处；通用后端根本不会导入它。

```bash
git clone https://github.com/XXNN-code/VASP_Agent.git
cd VASP_Agent

conda create -n vasp-agent python=3.10 -y
conda activate vasp-agent
pip install -U pip
pip install -r requirements.txt

cp .env.example .env
```

**English** — If you plan to use only `--agent-backend openai`, you can skip the Claude
Code CLI entirely (`claude-agent-sdk` is imported lazily).

**中文** — 如果你只打算用 `--agent-backend openai`，完全可以不装 Claude Code CLI（`claude-agent-sdk` 是惰性导入的）。

---

## 2. Configure the model endpoint / 配置模型端点

**English** — `.env` lives in the **code root** (the checkout), not in the working
directory. Two blocks matter: the model endpoint (optional — skip the whole block
if your backend agent carries its own credentials), and the VASP/POTCAR paths.

**中文** — `.env` 放在**代码根目录**（代码检出）里，不是放在工作目录里。其中有两块内容关键：模型端点（可选——后端 agent 已自带凭证时整块跳过），以及 VASP / POTCAR 路径。

```bash
# --- model endpoint (optional: only when this project supplies the upstream) ---
LLM_API_BASE=https://api.deepseek.com/v1
LLM_API_KEY=sk-xxxxxxxx
LLM_MODEL=deepseek-chat

# --- VASP resources ---
PMG_VASP_PSP_DIR=/home/you/potcar_library
VASP_CMD=vasp_std
```

**English** — Which backend runs is a separate decision, and it can be set in `.env`
too, so a project directory always runs the same way:

**中文** — 用哪个后端是另一个独立决定，同样可以写进 `.env`，这样某个项目目录每次运行的行为都一致：

```bash
VASP_AGENT_BACKEND=claude      # claude | openai | command
```

**English** — The endpoint variables are deliberately backend-neutral: `LLM_API_BASE`,
`LLM_API_KEY`, `LLM_MODEL` feed the `openai` backend too. If you prefer backend-specific
names, `VASP_AGENT_BASE_URL` / `VASP_AGENT_API_KEY` / `VASP_AGENT_MODEL` take precedence.

**中文** — 这几个端点变量刻意做成后端中立的：`LLM_API_BASE`、`LLM_API_KEY`、`LLM_MODEL` 同样喂给 `openai` 后端。若想用后端专用变量名，`VASP_AGENT_BASE_URL` / `VASP_AGENT_API_KEY` / `VASP_AGENT_MODEL` 优先级更高。

---

## 3. First run / 第一次运行

**English** — Three ways to run, all using the same `.env`. Start with the one-shot mode:
it needs no TTY and fails loudly instead of dropping you into a prompt.

**中文** — 三种运行方式，共用同一份 `.env`。先用单次执行模式：它不需要 TTY，出错会直接报错，而不是把你丢进一个交互提示里。

```bash
# (a) one-shot: one instruction, one reply, exit
python main.py --dir runs/hello --prompt "Create a POSCAR for Si and report the lattice constant"

# (b) interactive REPL (default mode, no browser)
python main.py --dir runs/hello

# (c) optional local web UI
python main.py --mode web --dir runs/hello
```

**English** — In the REPL you get a `You> / Agent>` loop. `quit` / `exit` / `q` archives the
trajectory and offers the consolidation step; `quit!` skips it; `Ctrl-C` leaves at once.

**中文** — REPL 里是 `You> / Agent>` 循环。`quit` / `exit` / `q` 会归档轨迹并询问是否执行 consolidation；`quit!` 跳过该步骤；`Ctrl-C` 立即退出。

**English** — Note that `--dir runs/hello` must already exist, because anything other than
omitting `--dir` is treated as an explicit path:

**中文** — 注意 `--dir runs/hello` 要求目录已经存在，因为除“不传 `--dir`”之外的写法都被当作显式路径：

```bash
mkdir -p runs/hello
python main.py --dir runs/hello --prompt "hello"
```

---

## 4. Choose an agent backend / 选择 agent 后端

**English** — The backend is *who runs the agent loop*. It is selected with
`--agent-backend NAME` or `VASP_AGENT_BACKEND`, and it can be changed per command
without touching files, config, or the workspace.

**中文** — 后端指的是**由谁执行 agent 循环**。用 `--agent-backend NAME` 或 `VASP_AGENT_BACKEND` 选择，可以按命令临时切换，不必改动文件、配置或工作目录。

### 4.1 `claude` — default / 默认

**English** — Nothing to configure beyond a working Claude Code CLI. The agent resolves
the CLI at startup (override → system install → on-demand install → SDK bundle).

**中文** — 除了一个可用的 Claude Code CLI，无需额外配置。启动时会自动定位 CLI（覆盖变量 → 系统安装 → 按需安装 → SDK 内置）。

```bash
python main.py --dir runs/t1 --prompt "Relax Si with PBE and report the final energy"
# startup prints: [claude-code] system CLI OK: /usr/local/bin/claude (2.1.x ...)
```

### 4.2 `openai` — any OpenAI-compatible endpoint / 任意 OpenAI 兼容端点

**English** — A self-contained tool-calling loop. The model is called directly, tools run
locally, results go back to the model until it stops. Works with DeepSeek, Qwen, Kimi,
vLLM, Ollama, OpenRouter, Azure-style gateways, etc.

**中文** — 一个自带完整循环的工具调用 agent：直接调用模型，本地执行工具，结果回传模型，直到模型停止。可用于 DeepSeek、Qwen、Kimi、vLLM、Ollama、OpenRouter、Azure 风格网关等。

```bash
export VASP_AGENT_BACKEND=openai
export LLM_API_BASE=https://api.deepseek.com/v1
export LLM_API_KEY=sk-xxxxxxxx
export LLM_MODEL=deepseek-chat

python main.py --dir runs/t1 --prompt "Relax Si with PBE and report the final energy"
# startup prints: [agent] backend: openai
```

**English** — Local models need no key but the variable must still be set; any placeholder
works. Raise `VASP_AGENT_MAX_STEPS` (default 60) for long workflows that chain many tool
calls.

**中文** — 本地模型不需要 key，但变量仍要设置，随便给个占位值即可。对于会连续调用很多工具的长流程，可以调大 `VASP_AGENT_MAX_STEPS`（默认 60）。

```bash
export LLM_API_BASE=http://127.0.0.1:11434/v1
export LLM_API_KEY=ollama
export LLM_MODEL=qwen2.5-coder:32b
export VASP_AGENT_MAX_STEPS=120
```

### 4.3 `command` — any external agent CLI / 任意外部 agent CLI

**English** — Use this when the agent already exists as a CLI (Codex, Gemini CLI, aider,
your own script). The prompt is written to stdin unless `{prompt}` appears in the
template. `{workspace}` and `{model}` are substituted as well.

**中文** — 当 agent 本身已经是一个 CLI（Codex、Gemini CLI、aider、你自己的脚本）时用这个后端。指令默认写入 stdin，除非模板里含 `{prompt}`；`{workspace}` 与 `{model}` 同样会被替换。

```bash
export VASP_AGENT_BACKEND=command
export VASP_AGENT_CLI_COMMAND="codex exec --skip-git-repo-check -"

python main.py --dir runs/t1 --prompt "Relax Si with PBE"
# startup prints: [llm] external agent CLI: codex exec ...
```

**English** — If the CLI emits structured events instead of plain text, switch the parser
on. `text` is the default.

**中文** — 如果该 CLI 输出的是结构化事件而不是纯文本，打开 JSONL 解析。默认是 `text`。

```bash
export VASP_AGENT_CLI_OUTPUT=jsonl   # text | jsonl
```

**English** — Important limitation: the external CLI brings its own tools, so
`setup_vasp_inputs` and the literature-search tools are unavailable in this mode. The
workspace, the system prompt and the skills still apply.

**中文** — 一个重要限制：外部 CLI 自带工具集，因此本模式的 `setup_vasp_inputs` 与文献检索工具不可用。工作目录、系统提示与 skills 仍然生效。

### 4.4 Switching back and forth / 来回切换

**English** — Backends are interchangeable on the same task and the same directory. Because
each session logs identically, you can compare them afterwards.

**中文** — 在同一任务、同一目录上，后端可以互换。由于每次会话的日志格式一致，事后可以直接对比。

```bash
# each backend needs its own credentials first
# 每个后端请先配好自己的凭证（Claude 登录态 / API key / 外部 CLI 命令）
for b in claude openai command; do
  mkdir -p runs/cmp-$b
  VASP_AGENT_BACKEND=$b python main.py --dir runs/cmp-$b --prompt "Relax Si with PBE"
done
```

---

## 5. Move the working directory / 切换工作目录

**English** — This is the part people get wrong: the backend does **not** decide where
files go. `--dir` does, and it behaves identically for all three backends.

**中文** — 这是最容易搞错的一点：**后端不决定文件写到哪里**，`--dir` 才决定，而且三种后端的行为完全一致。

| You type / 你输入 | Workspace / 工作目录 | Notes / 说明 |
| --- | --- | --- |
| `--dir /scratch/me/Si` | `/scratch/me/Si` | must exist / 必须已存在 |
| `cd /scratch/me/Si && python .../main.py --dir .` | `/scratch/me/Si` | HPC idiom / HPC 常用写法 |
| `--dir ./runs/foo` | `./runs/foo` | relative as given / 按给定相对路径 |
| `--dir ../other` | `../other` | relative as given / 按给定相对路径 |
| `--dir mytask` | `<code root>/runs/mytask` | legacy bare name / 旧行为裸名 |
| *(omitted / 不传)* | `<code root>/runs/<timestamp>` | auto-created / 自动创建 |

**English** — Three backends, one directory, zero surprises:

**中文** — 三个后端、一个目录，行为完全可预期：

```bash
cd /scratch/me/Si
python /home/you/VASP_Agent/main.py --dir .
VASP_AGENT_BACKEND=openai python /home/you/VASP_Agent/main.py --dir .
VASP_AGENT_BACKEND=command python /home/you/VASP_Agent/main.py --dir .
```

Each run prints the same confirmation / 每次运行都会打印同样的确认信息：

```text
[agent] backend: openai
[runtime] code root: /home/you/VASP_Agent
[runtime] workspace: /scratch/me/Si  (exported as VASP_AGENT_WORKSPACE)
[runtime] skills: skills linked into the workspace: /scratch/me/Si/.claude/skills -> /home/you/VASP_Agent/.claude/skills
```

**English** — What changes and what does not when you move the directory:

**中文** — 切换目录时，什么变了、什么没变：

| Item / 项目 | Moves with `--dir`? / 随 `--dir` 变化？ |
| --- | --- |
| VASP inputs/outputs, subdirectories, job scripts / VASP 输入输出、子目录、作业脚本 | yes / 是 |
| `log.jsonl`, `conversation_turns.jsonl`, `.agent_history.json` | yes / 是 |
| `.env`, `VASP_AGENT_BACKEND`, API keys / `.env`、后端设置、密钥 | no — always code root / 否，始终在代码根目录 |
| `.claude/skills` | no — symlinked into each workspace / 否，软链进每个工作目录 |

**English** — Two gotchas worth memorising: an explicit `--dir` is never created for you
(you get `Directory does not exist ... (create it first: mkdir -p ...)`), and a bare name
such as `--dir mytask` is *not* relative to where you stand — it means
`<code root>/runs/mytask`.

**中文** — 两个值得记住的坑：显式 `--dir` 不会替你创建目录（会报 `Directory does not exist ... (create it first: mkdir -p ...)`）；裸名 `--dir mytask` **不是**相对当前目录，而是 `<代码根目录>/runs/mytask`。

---

## 6. Resume vs. start clean / 恢复会话还是干净重开

**English** — Pointing `--dir` at an existing workspace resumes it. `claude` reads the
session id from `log.txt`; `openai` reloads `<workspace>/.agent_history.json`; `command`
is stateless per turn (files persist, dialogue does not).

**中文** — 把 `--dir` 指向已有工作目录就是恢复会话。`claude` 从 `log.txt` 读 session id；`openai` 重新加载 `<工作目录>/.agent_history.json`；`command` 每轮无状态（文件保留，对话不保留）。

```bash
python main.py --dir runs/t1 --prompt "Now check the OSZICAR and tell me if it converged"
# [runtime] ... ; Resuming session: openai-xxxxxxxx
```

**English** — `--no-resume` skips the native resume, but earlier turns are *still* injected
as plain text from `log.jsonl` into the system prompt. For a genuinely clean conversation in
an existing directory, pass both flags:

**中文** — `--no-resume` 只跳过原生恢复，之前的对话仍会以纯文本形式从 `log.jsonl` 注入系统提示。要在已有目录里得到真正干净的对话，两个参数一起传：

```bash
python main.py --dir runs/t1 --no-resume --no-inject-persist --prompt "Start over"
# New session (no resume, or no session_id in the log)
```

**English** — Use `--no-inject-persist` alone when you want the native session but not the
text dump; use `--no-resume` alone to debug a corrupted session while keeping the workspace.

**中文** — 只想去掉文本注入、保留原生会话，就单独用 `--no-inject-persist`；只想在保留工作目录的同时调试损坏的会话，就单独用 `--no-resume`。

---

## 7. Batch runs / 批处理

**English** — `batch_runner.py` drives the structural-relaxation and band-gap task tables
and honours the same backend selection. Always dry-run first to see the task list.

**中文** — `batch_runner.py` 驱动结构弛豫与带隙任务表，并遵循同样的后端选择。先用 dry-run 看清任务清单。

```bash
# inspect / 先看清单
python batch_runner.py --tasks relax bandgap --dry-run

# run / 正式运行
python batch_runner.py --tasks relax --materials Al AlN
python batch_runner.py --tasks bandgap --materials Si GaN

# same switch as main.py / 与 main.py 相同的开关
VASP_AGENT_BACKEND=openai python batch_runner.py --tasks relax --materials Si
python batch_runner.py --tasks relax --agent-backend command
```

**English** — Each material gets its own subdirectory under the run directory, so a failed
case does not poison its neighbours.

**中文** — 每个材料在运行目录下各有子目录，单个算例失败不会污染相邻算例。

---

## 8. HPC layout / HPC 目录布局

**English** — Keep the checkout on home (small, backed up), run the calculation on scratch.
Launch from inside the compute directory so every relative path lands on scratch.

**中文** — 代码检出放 home（容量小、有备份），计算放 scratch。从计算目录里启动，所有相对路径就都落在 scratch 上。

```bash
# one-time / 一次性
cd /home/you && git clone https://github.com/XXNN-code/VASP_Agent.git
cp VASP_Agent/.env.example VASP_Agent/.env   # edit it once / 在这里改一次

# every job / 每次算例
cd /scratch/MXene/SAC-MXene
python /home/you/VASP_Agent/main.py --dir . --prompt "Relax this structure with PBE"
```

**English** — Under a scheduler, the same two lines go in the job script; add
`--agent-backend` if you are not using Claude. `VASP_AGENT_WORKSPACE` is exported to child
processes, so helper scripts can find the compute directory without relying on `cwd`.

**中文** — 放进调度器作业脚本时就是同样两行；若不用 Claude，加上 `--agent-backend`。`VASP_AGENT_WORKSPACE` 会导出给子进程，辅助脚本无需依赖 `cwd` 就能定位计算目录。

```bash
#!/usr/bin/env bash
#SBATCH --job-name=vasp-agent
#SBATCH --nodes=1
cd /scratch/MXene/SAC-MXene
export VASP_AGENT_BACKEND=openai
python /home/you/VASP_Agent/main.py --dir . --prompt "Run the PBE relaxation in pbe_scf and report convergence"
```

**English** — Caveat: session artifacts live in the workspace, so wiping scratch also wipes
resume history (the Claude SDK transcript itself remains under `~/.claude/projects/`). Copy
`log.jsonl` somewhere safe if a run matters.

**中文** — 注意：会话产物写在工作目录里，清理 scratch 会连恢复历史一起删掉（Claude SDK 自身的记录仍在 `~/.claude/projects/`）。重要运行请把 `log.jsonl` 复制到安全位置。

---

## 9. Verify your setup / 自检清单

**English** — Run these five checks after any change of backend or directory. Each has a
distinct expected line, so a silent misconfiguration becomes visible immediately.

**中文** — 每次换后端或换目录后跑这五项检查。每项都有明确的预期输出，配置错了会立刻暴露。

| Check / 检查 | Command / 命令 | Expected / 预期 |
| --- | --- | --- |
| Backend is what you think / 后端是否符合预期 | `python main.py --prompt hi` | `[agent] backend: openai`（或 `claude` / `command`） |
| Workspace is where you think / 工作目录是否正确 | same run / 同上 | `[runtime] workspace: /your/path` |
| Skills resolve / skills 是否能用 | same run / 同上 | `skills linked into the workspace: ...`（workspace 在 code root 之外 / outside the code root）或 `skills are found by the normal parent-directory walk`（在 code root 之内 / inside it） |
| Keys are visible / 密钥是否可见 | `python -c "import os;print(bool(os.getenv('LLM_API_KEY') or os.getenv('VASP_AGENT_API_KEY')))"` | `True` |
| SDK is optional / SDK 是否真可选 | `pip show claude-agent-sdk`（允许查不到 / may be absent） | `openai` 后端仍能跑 / `openai` still works |

**English** — A quick end-to-end assertion you can script:

**中文** — 可以直接写进脚本的端到端断言：

```bash
cd runs/t1
out=$(VASP_AGENT_BACKEND=openai python ../../main.py --dir . --prompt "hi" 2>&1)
echo "$out" | grep -q "\[agent\] backend: openai" && echo "backend OK"
echo "$out" | grep -q "\[runtime\] workspace: $(pwd -P)" && echo "workspace OK"
```

---

## 10. Troubleshooting / 排错

| Symptom / 现象 | Cause / 原因 | Fix / 处理 |
| --- | --- | --- |
| `Directory does not exist: ... (create it first: mkdir -p ...)` | explicit `--dir` is never auto-created / 显式 `--dir` 不自动创建 | `mkdir -p <path>` first / 先建目录 |
| `argument --agent-backend: invalid choice: 'foo'` | only `claude`, `openai`, `command` exist / 只有这三个后端 | fix the spelling / 改正拼写 |
| `openai backend needs an API key: set LLM_API_KEY (or VASP_AGENT_API_KEY) in .env` | key not exported / key 未设置 | export it, or put it in `.env` / 导出或写进 `.env` |
| claude backend fails auth without project config / claude 后端未配项目内凭证就报鉴权错 | the backend agent itself is not configured / agent 自身没配好 | configure the agent on its side (`claude` login / `~/.claude`), or set `LLM_API_BASE` + `LLM_API_KEY` here / 在 agent 侧完成配置，或在本项目补上这两个变量 |
| Model replies but never touches files / 模型只说话不动手 | model lacks function calling, or `setup_vasp_inputs` unavailable in `command` mode / 模型不支持工具调用，或 `command` 模式无内置工具 | switch model, or use `openai` backend / 换模型或改用 `openai` 后端 |
| `Skill` tool fails inside scratch / 在 scratch 里 `Skill` 报错 | skills link missing (read-only workspace) / 软链创建失败（目录只读） | check the `[runtime] skills:` line; use `--no-skill-link` / 看该行输出，或用该参数 |
| Same prompt, different answers after a "fresh" run / 以为重开却延续了旧上下文 | `--no-resume` alone still injects history / 只加 `--no-resume` 仍注入历史 | add `--no-inject-persist` / 加上该参数 |
| Runs slowly, hits a limit / 跑到一半停下 | `VASP_AGENT_MAX_STEPS` reached / 达到工具轮数上限 | raise it (e.g. 120) / 调大，如 120 |

**English** — Logs are the fastest way to see what actually happened: `log.jsonl` is written
incrementally per message, and `claude_stderr.log` captures the CLI's stderr for the
`claude` backend.

**中文** — 想搞清楚实际发生了什么，日志最快：`log.jsonl` 按消息逐条写入，`claude` 后端还会把 CLI 的 stderr 写进 `claude_stderr.log`。

---

## 11. Add your own backend / 接入自己的后端

**English** — Subclass `AgentBackend` in `src/agent_backend.py`, implement five methods, emit
the message types from `src/agent_messages.py`, and register the class in `_BACKENDS`. The
rest of the runtime — CLI printer, web UI, event log, scheduler — needs no changes.

**中文** — 在 `src/agent_backend.py` 里继承 `AgentBackend`，实现五个方法，发出 `src/agent_messages.py` 定义的消息类型，并把类注册进 `_BACKENDS`。运行时其余部分——CLI 打印器、web UI、事件日志、调度器——都不需要改。

```python
class MyBackend(AgentBackend):
    async def connect(self) -> None: ...
    async def query(self, prompt: str, session_id: str = "default") -> None: ...
    async def receive_messages(self): ...      # yield AssistantMessage / ResultMessage
    async def interrupt(self) -> None: ...
    async def disconnect(self) -> None: ...

_BACKENDS["myagent"] = MyBackend
```

**English** — Two contracts to respect: `receive_messages` must eventually yield a
`ResultMessage` (the CLI and the one-shot mode both terminate on it), and every assistant
turn should be emitted as an `AssistantMessage` so the event log and web history stay
consistent with the other backends.

**中文** — 两条必须遵守的约定：`receive_messages` 最终必须产出一个 `ResultMessage`（CLI 与单次模式都靠它收尾）；每个 assistant 回合都要以 `AssistantMessage` 发出，这样事件日志与 web 历史才能与其他后端保持一致。

---

**English** — That is the whole loop: install once, pick a backend per command, point
`--dir` at wherever the calculation should live. Nothing else needs editing.

**中文** — 全流程就这些：装一次，每条命令选后端，用 `--dir` 指向计算该待的地方。其他什么都不用改。
