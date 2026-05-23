# DS-Summary

利用 DeepSeek 的长上下文和低成本优势，为大型项目生成结构化代码摘要。输出精炼的 Markdown 文档，让高精尖但上下文窗口有限的 AI 模型（如 Claude、GPT-4）也能高效理解整个代码库。

## 核心思路

**两阶段架构**：DeepSeek 当"压缩器"，把源码浓缩为信息密度极高的摘要 → 喂给更贵的模型当上下文。

## 功能

- **逐文件摘要**：`file.py` → `file.md`，1:1 对照，方便查阅
- **多语言支持**：Python, TypeScript, Go, Java, Rust, C/C++, Ruby, PHP, Kotlin, Swift, C# 等 30+ 语言
- **增量更新**：MD5 缓存机制，未修改的文件自动跳过
- **`--deep` 架构讲解**：把所有文件一次性喂给 DeepSeek，生成跨文件关系讲解（不是 IDE 那种静态调用图，而是解释"为什么"的讲解版）

## 快速开始

```bash
pip install openai

# 基本用法：生成逐文件摘要
python summarize.py ./your_project --api-key YOUR_DEEPSEEK_KEY

# 深度模式：额外生成 _overview.md 架构讲解
python summarize.py ./your_project --deep --api-key YOUR_DEEPSEEK_KEY

# 指定语言
python summarize.py ./your_project --ext .py .go .ts
```

## 输出示例

```
your_project/
├── main.py
├── utils.py
└── summaries/          ← 生成的摘要
    ├── main.md
    ├── utils.md
    └── _overview.md    ← --deep 模式生成的架构讲解
```

## 参数

| 参数 | 说明 |
|------|------|
| `input_dir` | 源码目录 |
| `-o` | 输出目录（默认 `input_dir/summaries/`） |
| `--api-key` | DeepSeek API Key（或设环境变量 `DEEPSEEK_API_KEY`） |
| `--base-url` | API 地址（默认 `https://api.deepseek.com`） |
| `--model` | 模型名（默认 `deepseek-chat`） |
| `--force` | 忽略缓存，强制重新生成 |
| `--ext` | 指定文件扩展名（如 `.py .js`） |
| `--deep` | 生成跨文件架构讲解 `_overview.md` |

## License

MIT
