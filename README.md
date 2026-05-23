# DeepSeek Summary

> **The best AI models can't help you if they can't see your code.**
>
> **最强的 AI 模型，看不到你的代码也白搭。**

---

## The Problem / 问题

You're working on a large project — 200 files, 50,000 lines of code. You want Claude or GPT-5.5 to help you refactor, debug, or understand the architecture. But these top-tier models have a context window of 128K–200K tokens. Your codebase is 800K tokens.

So you start copy-pasting. A file here, a file there. You lose cross-file context. The AI gives you advice that breaks something in a module it never saw. You paste more files, hit the context limit, start over. An hour later you've spent more time feeding the AI than actually coding.

**Sound familiar?**

你的项目有 200 个文件、5 万行代码。你想让 Claude 或 GPT-5.5 帮你重构、调试、梳理架构。但这些顶级模型的上下文窗口只有 128K–200K token，而你的代码库有 80 万 token。

于是你开始复制粘贴。这个文件贴一点，那个文件贴一点。跨文件的上下文丢了，AI 给的建议在另一个它没看到的模块里炸了。你继续贴，撞上了上下文限制，只能从头再来。一个小时过去，你喂 AI 的时间比写代码还长。

**是不是很熟悉？**

---

## The Insight / 思路

Here's the thing: **not all AI models are equal, but they can work together.**

DeepSeek has a massive context window and costs almost nothing. Claude and GPT-5.5 are brilliant but expensive and context-limited.

What if you let the cheap model **read** your entire codebase, and produce a compressed, structured summary — then feed *that* to the expensive model as context?

That's exactly what this tool does.

**DeepSeek reads everything. Claude reads the summary. You get the best of both worlds.**

关键洞察：**AI 模型各有所长，但它们可以协作。**

DeepSeek 上下文窗口巨大，价格几乎可以忽略。Claude 和 GPT-5.5 极其聪明，但贵且上下文有限。

如果让便宜的模型**通读**你的整个代码库，产出一份压缩的、结构化的摘要——然后把摘要喂给贵的模型当上下文呢？

这就是这个工具做的事。

**DeepSeek 负责读，Claude 负责想。两全其美。**

---

## What It Does / 功能

### Per-file Summaries / 逐文件摘要

Every source file gets a structured Markdown summary: module responsibilities, exported APIs, function signatures with types, internal design decisions, and the *why* behind each choice — not just *what* the code does.

每个源文件生成一份结构化 Markdown 摘要：模块职责、导出接口、带类型的函数签名、内部设计决策，以及每个选择背后的*为什么*——不只是代码*做了什么*。

```
your_project/           summaries/
├── auth.py        →    ├── auth.md
├── database.go    →    ├── database.md
├── api.ts         →    ├── api.md
└── utils.rs       →    └── utils.md
```

### `--deep` Mode: Architecture Narrative / 架构讲解模式

Your IDE can show you "A calls B". So what?

`--deep` feeds **all** source files to DeepSeek in one shot and generates an architectural narrative that no IDE can produce:

- **Why** module A calls module B — not just that it does
- **Data flow stories** — how data transforms as it moves through the system
- **Coupling analysis** — what's tightly coupled, what's well-decoupled, where the hidden dependencies are
- **Onboarding guide** — where a new engineer should start reading, and where the landmines are

你的 IDE 能告诉你"A 调用了 B"。然后呢？

`--deep` 模式把**所有**源文件一次性喂给 DeepSeek，生成 IDE 无法产出的架构讲解：

- **为什么** A 要调 B——不只是告诉你调了
- **数据流叙事**——数据在系统中如何流动和变换
- **耦合分析**——哪里耦合过紧、哪里解耦得好、隐式依赖藏在哪
- **新人指南**——新工程师该从哪看起、哪些地方容易踩坑

---

## Quick Start / 快速开始

```bash
pip install openai

# Generate per-file summaries / 生成逐文件摘要
python summarize.py ./your_project --api-key YOUR_DEEPSEEK_KEY

# Deep mode: also generate _overview.md / 深度模式：额外生成架构讲解
python summarize.py ./your_project --deep --api-key YOUR_DEEPSEEK_KEY

# Specific languages only / 只处理指定语言
python summarize.py ./your_project --ext .py .go .ts
```

## Parameters / 参数

| Parameter | Description |
|-----------|-------------|
| `input_dir` | Source code directory / 源码目录 |
| `-o` | Output directory (default: `input_dir/summaries/`) / 输出目录 |
| `--api-key` | DeepSeek API Key (or set `DEEPSEEK_API_KEY` env var) |
| `--base-url` | API base URL (default: `https://api.deepseek.com`) |
| `--model` | Model name (default: `deepseek-chat`) / 模型名称 |
| `--force` | Regenerate all summaries, ignore cache / 忽略缓存，强制重新生成 |
| `--ext` | File extensions to process (e.g., `.py .js`) / 要处理的扩展名 |
| `--deep` | Generate cross-file architecture narrative / 生成跨文件架构讲解 |

## Supported Languages / 支持语言

Python, JavaScript/JSX, TypeScript/TSX, Java, Go, Rust, C, C++, C#, Ruby, PHP, Kotlin, Swift, Scala, R, Lua, Shell, Perl, Dart, Vue, Svelte — 30+ extensions in total.

## How It Works / 工作原理

```
┌─────────────┐     per-file      ┌─────────────┐
│ Source Code  │ ──── prompt ────→ │  DeepSeek   │
│ 200 files    │                   │  (cheap,    │
│ 800K tokens  │ ◄── summaries ── │   long ctx) │
└─────────────┘                   └─────────────┘
       │
       ▼  summaries ≈ 30K tokens
┌─────────────┐                   ┌─────────────┐
│  Summaries  │ ──── as ctx ────→ │ Claude/GPT  │
│  .md files  │                   │  (smart,    │
│  30K tokens │ ◄── insights ──── │   expensive)│
└─────────────┘                   └─────────────┘
```

- **Incremental**: MD5 hash cache — unchanged files are skipped automatically
- **增量更新**：MD5 哈希缓存——未修改的文件自动跳过

## Use as MCP Server / 作为 MCP 服务使用

This tool can run as an MCP server, letting AI agents (Claude Code, Cursor, etc.) call it directly — no manual commands needed.

这个工具可以作为 MCP server 运行，让 AI agent（Claude Code、Cursor 等）直接调用——不用手动敲命令。

### Setup / 配置

Add to your Claude Code config (`~/.claude/claude_desktop_config.json` or project `.mcp.json`):

```json
{
  "mcpServers": {
    "deepseek-summary": {
      "command": "python",
      "args": ["D:/path/to/mcp_server.py"],
      "env": {
        "DEEPSEEK_API_KEY": "your-key-here"
      }
    }
  }
}
```

### Available Tools / 可用工具

| Tool | Description |
|------|-------------|
| `summarize_project` | Generate per-file summaries / 生成逐文件摘要 |
| `deep_analyze` | Generate architecture narrative / 生成跨文件架构讲解 |
| `read_summary` | Read a generated summary / 读取已生成的摘要 |

### Example / 示例

Once configured, just tell your AI agent:

配置好后，直接对 AI agent 说：

> "帮我用 deepseek-summary 分析一下 ./src 目录的架构"
>
> "Summarize my project at ./src with deep analysis"

The agent will call the MCP tools automatically.

## License

MIT
