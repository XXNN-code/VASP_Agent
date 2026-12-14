# VASP Agent（中文版）

[English](README.md) · **中文** · [使用教程 Tutorial (EN / 中文)](TUTORIAL.md)

> 本文件是 [README.md](README.md) 的中文译本；若两者不一致，以英文版为准。

本仓库是论文的公开配套代码库：

**VASP Agent: An Agentic Framework for Autonomous First-principles Calculations**

仓库包含 VASP Agent 运行时、skill（技能）库、论文中全部实验的输入文件，以及每个实验对应的脚本与结果。原始 VASP 输出与 agent 会话日志可在合理请求下向通讯作者索取。

> **本仓库是 [Phoinikas03/VASP_Agent](https://github.com/Phoinikas03/VASP_Agent) 的修改分支（fork）。**
> agent 运行时、skill 库与实验数据保持原样，仅改造前端以支持无桌面的纯终端部署。完整改动清单见 [Fork：改了什么](#fork改了什么)。

## Fork：改了什么

- **上游**：[Phoinikas03/VASP_Agent](https://github.com/Phoinikas03/VASP_Agent)，基线提交 `a40b734`（"VASP Agent public repository"）。
- **目标**：让 agent 能在没有桌面环境的机器上运行——不需要浏览器、不需要 GUI，甚至不需要交互式 TTY（SSH 脚本、cron、批处理调度器）。

所有改动都集中在入口点及其文档上：

1. **CLI 优先。** `--mode cli` 一直是默认模式；只有显式传入 `--mode web` 才会导入 web UI，`aiohttp` 也是惰性加载，因此无头主机上不需要任何 GUI 相关依赖。
2. **`--prompt` 单次执行模式**（`src/main.py: _run_prompt_once`）。提交一条指令、打印回复、在收到第一个 `ResultMessage` 后退出。适用于 SSH 一行命令、cron 任务以及没有交互式 stdin 的工作流引擎。与 `--mode web` 互斥（同时使用退出码为 2）。
3. **Claude Code CLI 定位**（`src/main.py: resolve_claude_cli`）。查找顺序：(1) 通过 `VASP_AGENT_CLI_PATH` / `CLAUDE_CODE_PATH` 环境变量显式指定；(2) `PATH` 上或常见安装位置处的系统级 `claude`，并用 `claude --version` 验证可用；(3) 按需安装：先用 curl/wget 执行 `install.sh`，失败则回退到 `npm install -g @anthropic-ai/claude-code`；(4) 最后才使用 `claude-agent-sdk` 自带的 CLI。结果在每个进程中只解析一次，并通过 `cli_path` 传入。
4. **文档。** README 增加了无头/CLI 章节，说明交互式 REPL、用 `--dir` 恢复会话以及 `--prompt` 的用法。
5. **可插拔的 agent 后端。** 把对 Claude Code 的耦合隔离到 `src/agent_backend.py`：`--agent-backend openai` 在任意 OpenAI 兼容端点上运行内置工具循环，`--agent-backend command` 可驱动任意外部 agent CLI。`claude` 仍是默认后端，行为与之前一致。见 [Agent 后端](#agent-后端claude-只是默认值不是硬性依赖)。
   **后端与工作目录是两个独立开关**：三种后端用完全相同的 `--dir` 语义选择工作目录。见 [切换工作目录](#切换工作目录对所有后端一致)。

未改动：`src/scheduler`、`src/tool_wrapper`、`.claude/skills` 技能库、`webui/`、`experiments/`、`data/`。结果与上游保持可复现。

## 仓库结构

```text
main.py             CLI / Web 入口
batch_runner.py     结构弛豫与带隙任务的批处理运行器
src/                agent 运行时、工具、调度器与 LiteLLM 桥接
webui/              本地 Web 界面
tools/              仓库导出辅助脚本
.claude/skills/     VASP Agent 技能库
data/               实验输入：任务表、初始结构、参考值
experiments/        每个实验一个目录：脚本与结果
```

## 实验

`experiments/README.md` 说明了每个实验对应论文中的哪张表、哪张图，以及用于复现结果的脚本。实验 01–05 属于初次投稿，实验 06–09 为修回时新增：

| 目录 | 实验内容 |
| --- | --- |
| `01_structural_relaxation` | 40 个结构弛豫，对比基于 LLM 的工作流基线 |
| `02_bandgap` | 24 个 PBE→HSE 带隙，对比基于 LLM 的工作流基线 |
| `03_sol27lc_dreams` | Sol27LC 晶格常数，对比 DREAMS |
| `04_co_pt111_adsorption` | CO/Pt(111) 吸附位点偏好 |
| `05_failure_recovery` | 失败分类体系与 LiFePO4 恢复案例 |
| `06_sol27lc_deepseek_v4_repeats` | 用 DeepSeek v4 重复三次 Sol27LC |
| `07_atomate2_comparison` | 与 atomate2、custodian 的对比 |
| `08_skill_ablation` | 有无领域 skill 的 Sol27LC 消融实验 |
| `09_mgo_phonon` | MgO 声子工作流，以及 `workflow-phonon` 技能的生成 |

## 安装

```bash
conda create -n vasp-agent python=3.10 -y
conda activate vasp-agent
pip install -U pip
pip install -r requirements.txt
cp .env.example .env
```

编辑 `.env`，配置本地科学计算资源。VASP 赝势不随仓库分发；运行 VASP 任务前，请把 `PMG_VASP_PSP_DIR` 指向本地已授权的 POTCAR 库。

**模型端点一节可以整段不填。** 只要你的后端 agent 已经在别处配好——Claude Code CLI 自带的登录/设置，或外部 CLI 自己的配置——就把 `LLM_API_BASE` / `LLM_API_KEY` 留空，本项目直接调用这个已配置好的 agent。只有需要**本项目自己**提供上游时（如 `openai` 后端）才需要设置。

## Agent 后端：Claude 只是默认值，不是硬性依赖

运行时对接的是一个**agent 后端**，而不是专门对接 Claude Code。`src/agent_backend.py` 内置三种后端，用 `--agent-backend` 或 `VASP_AGENT_BACKEND` 选择：

| 后端 | 由谁执行 agent 循环 | 依赖 |
| --- | --- | --- |
| `claude`（默认） | 通过 `claude-agent-sdk` 调用 Claude Code CLI | `claude-agent-sdk` + Claude Code CLI |
| `openai` | 内置工具调用循环，对接任意 OpenAI 兼容的 `/chat/completions` 端点 | `openai` 包 + 一个 API key |
| `command` | 任意外部 agent CLI（Codex、Gemini CLI、aider、你自己的脚本） | 只需要那个 CLI |

三种后端共用同一套 skill（`.claude/skills`）、同一份系统提示、同一种工作目录结构和同一份事件日志，因此实验结果仍然可比。
**换后端不会移动工作目录，换工作目录也不会改变后端**，见 [切换工作目录](#切换工作目录对所有后端一致)。

```bash
# 1. Claude Code（原有行为，未改变）
python main.py --dir runs/task1

# 2. 任意 OpenAI 兼容模型：DeepSeek、Qwen、Kimi、vLLM、Ollama ...
export VASP_AGENT_BACKEND=openai
export LLM_API_BASE=https://api.deepseek.com/v1
export LLM_API_KEY=sk-...
export LLM_MODEL=deepseek-chat
python main.py --dir runs/task1 --prompt "弛豫 Si 并报告最终能量"

# 3. 任意 agent CLI：模板里没有 {prompt} 时，指令从 stdin 传入
export VASP_AGENT_BACKEND=command
export VASP_AGENT_CLI_COMMAND="codex exec --skip-git-repo-check -"
python main.py --dir runs/task1 --prompt "同一件事，换个 agent 干"
```

### 切换工作目录（对所有后端一致）

后端决定**由谁执行 agent**，`--dir` 决定**在哪儿干活**。两者互不影响：三种后端接受完全相同的 `--dir` 写法，把文件写进同一个工作目录，也从该目录读取会话状态。

```bash
# 同一个目录，三种可互换的后端
python main.py --dir /scratch/me/Si-relax
VASP_AGENT_BACKEND=openai  python main.py --dir /scratch/me/Si-relax --prompt "弛豫 Si"
VASP_AGENT_BACKEND=command python main.py --dir /scratch/me/Si-relax --prompt "弛豫 Si"
```

`--dir` 的解析规则（CLI 与 `--mode web` 完全一致）：

| 写法 | 工作目录 | 适用场景 |
| --- | --- | --- |
| `--dir /scratch/me/Si-relax` | 就是该绝对路径 | scratch 上的绝对路径 |
| `cd /scratch/me/Si-relax && python .../main.py --dir .` | 当前目录 | HPC 常用写法，不用敲路径 |
| `--dir ./runs/foo`、`--dir ../other` | 按给定的相对路径 | 相邻目录 |
| `--dir mytask`（单层裸名） | `<代码根目录>/runs/mytask` | 兼容旧行为：把运行目录留在仓库下 |
| 不传该参数 | 自动新建 `<代码根目录>/runs/<时间戳>` | 一次性实验 |

三种后端共同遵守的规则：

- **显式指定的 `--dir` 必须已存在，裸名也一样。** 只有不传参数时才会自动创建带时间戳的目录；`--dir mytask` **不会**替你创建 `runs/mytask`，而是报错 `Directory does not exist: ... (create it first: mkdir -p ...)`。
- **复用目录等于恢复会话，而不是从头开始。** `claude` 从 `log.txt` 里记录的 session id 恢复；`openai` 重新加载 `<工作目录>/.agent_history.json`。（`command` 每轮都是无状态的：文件保留，对话不保留。）
  `--no-resume` 只是跳过原生的会话恢复，历史仍会以纯文本形式从 `log.jsonl` 注入；要在已有目录里得到真正干净的对话，请同时传 `--no-resume --no-inject-persist`。
- **`.env` 始终从代码根目录读取，不从工作目录读取。** 切到 scratch 不需要拷贝 API key 或端点配置，变的只是工作目录。
- **一个工作目录 = 一份历史。** 两个目录就是两段互不干扰的对话，这正是可以在同一任务上并行对比不同后端的原因。
- **相对路径始终相对工作目录。** `INCAR`、`OUTCAR`、各子目录、作业脚本以及会话日志（`log.jsonl`、`conversation_turns.jsonl`）都落在 `--dir` 指定的目录里。对 `command` 后端，子 CLI 以 `cwd=<工作目录>` 启动并导出 `VASP_AGENT_WORKSPACE`，`VASP_AGENT_CLI_COMMAND` 里的 `{workspace}` 也展开为同一路径。

代码根目录（skills、`.env`、POTCAR 库）与会话工作目录的划分，详见 [HPC：代码放 home，计算放 scratch](#hpc代码放-home计算放-scratch)。

### `openai` 后端

它是一个自带完整循环的 agent（`src/agent_backend.py` + `src/agent_tools.py`），不是代理层：直接调用模型，本地执行工具调用，把结果回传给模型，直到模型不再调用工具。它提供的工具与系统提示里用到的 Claude Code 工具面一一对应：

`Bash`（支持 `run_in_background`）、`TaskOutput`、`Read`、`Write`、`Edit`、`Glob`、`Grep`、`Skill`、`TodoWrite`，以及项目自带的 `setup_vasp_inputs` 和文献检索工具。

配置项：

| 环境变量 | 回退到 | 含义 |
| --- | --- | --- |
| `VASP_AGENT_BASE_URL` | `LLM_API_BASE` | OpenAI 兼容 base URL（服务商要求时请带上 `/v1`） |
| `VASP_AGENT_API_KEY` | `LLM_API_KEY` | API key |
| `VASP_AGENT_MODEL` | `LLM_MODEL` | 模型 id |
| `VASP_AGENT_MAX_STEPS` | `60` | 每轮用户输入允许的工具调用轮数 |

对话状态保存在 `<工作目录>/.agent_history.json`，所以即使没有 Claude 会话，`--dir` 的恢复机制照样可用。用 `Bash(run_in_background=true)` 启动的后台任务会在会话结束时被终止。

### `command` 后端

`VASP_AGENT_CLI_COMMAND` 是一个 shell 模板：`{prompt}`、`{workspace}`、`{model}` 会被替换。若模板中没有 `{prompt}`，指令将写入子进程的 stdin。`VASP_AGENT_CLI_OUTPUT=jsonl` 会按行解析 JSON 事件（`assistant` / `message` / `result`），而不是把 stdout 当作纯文本。

外部 CLI 自带工具集，因此本项目进程内的 `setup_vasp_inputs` 与检索工具在此模式下**不可用**；工作目录、skills 与系统提示仍然生效（skills 会软链到工作目录中）。

### 兼容性说明

- `claude-agent-sdk` 改为惰性导入。在没有安装 Claude Code 的机器上，`--agent-backend openai` 或 `command` 均可运行。
- 消息类型已迁移到 `src/agent_messages.py`（与 SDK 中的类型同形），因此 CLI 打印器、web UI、事件日志与调度器不再依赖 SDK 的类。任何后端写出的日志都能以相同方式反序列化。
- `batch_runner.py` 同样遵循 `VASP_AGENT_BACKEND`（也支持 `--agent-backend`）。

要新增第四种后端，在 `src/agent_backend.py` 中继承 `AgentBackend`（实现 `connect` / `query` / `receive_messages` / `interrupt` / `disconnect`），发出 `src/agent_messages.py` 中定义的消息，并把类注册进 `_BACKENDS`。运行时的其他部分无需改动。

## 运行任务

列出结构弛豫与带隙任务：

```bash
python batch_runner.py --tasks relax bandgap --dry-run
```

配置好模型端点、VASP 可执行文件与 POTCAR 路径后，运行指定任务：

```bash
python batch_runner.py --tasks relax --materials Al AlN
python batch_runner.py --tasks bandgap --materials Si GaN
```

交互式运行可用：

```bash
python main.py --mode web
```

### 无头 / 纯 CLI 用法（无需 GUI）

默认模式就是交互式终端 REPL，不需要浏览器或显示器。只有显式传入 `--mode web` 才会加载 web UI，因此在无头服务器（SSH、无 GUI）上直接运行：

```bash
python main.py
```

终端里会出现 `You> / Agent>` 对话循环，工具调用与结果就地打印。输入 `quit` / `exit` / `q` 退出（退出时会归档轨迹并询问是否执行 consolidation；用 `quit!` 跳过，Ctrl-C 立即退出）。重新进入已有工作目录即可恢复上次会话：

```bash
python main.py --dir runs/mytask
```

非交互场景（脚本、cron、远程 SSH 一行命令）用 `--prompt` 传入单条指令；agent 回复一次后进程退出：

```bash
python main.py --prompt "为 Si 的 PBE 弛豫生成 INCAR/KPOINTS/POSCAR 并运行"
python main.py --dir runs/mytask --prompt "检查上一次运行的 OSZICAR，告诉我是否收敛"
```

两种模式的模型端点配置（`.env`）完全相同。

### HPC：代码放 home，计算放 scratch

在集群上，代码检出通常只能放在容量小、有备份、有配额限制的 home 文件系统，而 VASP 计算必须跑在 scratch 上。因此 agent 把原本是同一个的两个路径拆开了：

| 概念 | 含义 | 示例 |
| --- | --- | --- |
| **代码根目录（Code root）** | 代码检出：`main.py`、`.env`、`.claude/skills`、POTCAR 库、用于轨迹摘要的 `runs/` | `/home/you/VASP_Agent` |
| **会话工作目录（Session workspace）** | SDK 的 `cwd`：所有 VASP 输入/输出文件、各算例子目录、作业脚本与会话日志 | `/scratch/MXene/SAC-MXene` |

**在计算目录里**启动 agent，用 `--dir` 指向它：

```bash
cd /scratch/MXene/SAC-MXene
python /home/you/VASP_Agent/main.py --dir .
# 等价于：python /home/you/VASP_Agent/main.py --dir "$PWD"
```

`--dir .` 与 `--dir "$PWD"` 等价；`--dir mytask` 这类裸名仍表示 `<代码根目录>/runs/mytask`（兼容旧行为）。`.env` 永远从代码根目录读取，不需要拷贝到 scratch。这种启动方式与后端无关：加上 `--agent-backend openai` 或 `command`，agent 依然在你当前所在的目录里工作。

启动阶段做了什么，以及每一步为什么重要：

1. **`cwd` 固定在工作目录。** agent 写入的所有相对路径（`INCAR`、`OUTCAR`、`configs/...`、`--dirs case1`）都落在 scratch 上，不占用 home 配额。
2. **skills 会链接进工作目录。** Claude Code 发现**项目级** skill 的方式是从会话 `cwd` 向上走到仓库根；从 `/scratch/...` 出发这段向上查找什么也找不到，于是即便系统提示里列出了 skill 名称，`Skill` 工具也会失败。启动时 `configure_runtime()` 会创建
   `<工作目录>/.claude/skills -> <代码根目录>/.claude/skills`，这样 `run-vasp`、`workflow-relax` 等就能像普通项目 skill 一样被解析。启动横幅会报告实际结果：

   ```text
   [runtime] code root: /home/you/VASP_Agent
   [runtime] workspace: /scratch/MXene/SAC-MXene  (exported as VASP_AGENT_WORKSPACE)
   [runtime] skills: skills linked into the workspace: /scratch/MXene/SAC-MXene/.claude/skills -> /home/you/VASP_Agent/.claude/skills
   ```

   这里只使用一种发现机制。如果既建软链又传 `add_dirs=[code_root]`，每个 skill 会被注册两次，而且 `--add-dir` 那一份会被重命名为 `<dir>:<run-vasp>`，导致目录里所有裸 skill 名失效。若无法创建软链（工作目录只读），代码会自动回退到 `add_dirs`；`--no-skill-link` 可强制走该路径（需要 Claude Code ≥ 2.1.257）。
3. **系统提示禁止为执行计算命令而 `cd` 回代码根目录。** skill 脚本以绝对路径调用（`python "<代码根目录>/.claude/skills/run-vasp/scripts/vasp_runner.py" --dirs "<工作目录>/pbe_scf"`），而 shell 始终留在工作目录——否则 `--dirs pbe_scf` 会把算例目录创建在代码检出里。
4. **`VASP_AGENT_WORKSPACE`** 会导出给每个子进程，临时脚本与 runner 无需依赖 shell 的 `cwd` 就能定位计算目录。

会话产物（`log.jsonl`、`conversation_turns.jsonl`、`.skill_coverage.json`、`claude_stderr.log`、`.vasp_run_state.json`）都写在**工作目录里**。好处是运行数据与计算文件放在一起；代价是清理 scratch 会一并删除上次会话的恢复历史——SDK 记录本身仍保存在 `~/.claude/projects/` 下。

### Claude Code CLI 的定位顺序（fork 新增）

启动时 agent 先找系统级的 `claude` 可执行文件，找不到就按需安装一个，最后才回退到 `claude-agent-sdk` 自带的 CLI：

| 顺序 | 来源 |
| --- | --- |
| 1 | `VASP_AGENT_CLI_PATH` / `CLAUDE_CODE_PATH` 环境变量 |
| 2 | `PATH` 上的 `claude`，或 `~/.local/bin/claude`、`/usr/local/bin/claude`、`/usr/bin/claude`、Homebrew 各前缀（用 `claude --version` 验证） |
| 3 | 按需安装：用 curl/wget 执行 `install.sh`，再尝试 `npm install -g @anthropic-ai/claude-code` |
| 4 | `claude-agent-sdk` wheel 内置的 CLI |

解析结果会在启动时打印一次（`[claude-code] system CLI OK: ...`）。在离线或受限主机上，请预先安装 Claude Code（或设置上面的覆盖变量），让第 2 步直接成功，避免触发下载。

其他实验的运行脚本见对应的 `experiments/` 目录说明。
