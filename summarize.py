"""
代码摘要生成器 - 用 DeepSeek 为源代码文件生成结构化 Markdown 摘要
支持 Python, JavaScript/TypeScript, Java, Go, Rust, C/C++, Ruby, PHP, Kotlin, Swift, C# 等语言
"""

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

from openai import OpenAI

LANG_MAP = {
    ".py": "Python",
    ".js": "JavaScript",
    ".jsx": "JavaScript (React)",
    ".ts": "TypeScript",
    ".tsx": "TypeScript (React)",
    ".java": "Java",
    ".go": "Go",
    ".rs": "Rust",
    ".c": "C",
    ".h": "C/C++ Header",
    ".cpp": "C++",
    ".cc": "C++",
    ".cxx": "C++",
    ".hpp": "C++ Header",
    ".rb": "Ruby",
    ".php": "PHP",
    ".kt": "Kotlin",
    ".kts": "Kotlin Script",
    ".swift": "Swift",
    ".cs": "C#",
    ".scala": "Scala",
    ".r": "R",
    ".R": "R",
    ".lua": "Lua",
    ".sh": "Shell",
    ".bash": "Shell",
    ".zsh": "Shell",
    ".pl": "Perl",
    ".pm": "Perl",
    ".dart": "Dart",
    ".vue": "Vue",
    ".svelte": "Svelte",
}

DEFAULT_EXTENSIONS = list(LANG_MAP.keys())

SUMMARY_PROMPT = """\
你是一个代码文档专家。请为以下 {language} 源文件生成结构化摘要，供其他 AI 模型作为上下文使用。

要求：
1. 精确、信息密度高，不要废话
2. 保留所有函数/方法/类/接口/结构体的完整签名（含类型标注，如果该语言支持）
3. 重点说明"为什么这样设计"而非仅仅描述"做了什么"
4. 如果有复杂算法或非显而易见的逻辑，用一句话解释核心思路
5. 根据该语言的惯用术语来描述（如 Go 用 struct/interface，Rust 用 trait/impl，Java 用 class/interface 等）

请严格按照以下 Markdown 格式输出（根据文件内容灵活调整，没有的部分可以省略）：

# {filename} 模块摘要

## 模块职责
（一句话概括此文件的核心职责）

## 依赖
- `module/package/crate` — 用途说明

## 导出接口
（列出该文件对外暴露的公开 API：exported 函数、public 类/方法、pub 结构体等）

## 函数与类型

### `function_name(param1: type, param2: type) -> return_type`
- **功能**：做什么
- **关键逻辑**：核心实现思路（如有）
- **注意事项**：调用者需要知道的边界条件/副作用（如有）

### `class/struct/interface TypeName`
- **职责**：这个类型负责什么
- **关键字段/属性**：简要说明
- **关键方法**：
  - `method(params) -> type` — 做什么

## 内部设计决策
（如有非显而易见的架构选择，在此说明原因）

---

以下是源文件内容：

文件名：{filename}
语言：{language}

```{lang_code}
{code}
```
"""

DEEP_PROMPT = """\
你是一个资深软件架构师。以下是一个项目中所有源文件的内容。请生成一份**跨文件关系讲解文档**，这不是简单的调用关系图（IDE 已经能做到），而是一份只有资深工程师才能写出的架构讲解。

要求：
1. **模块间调用关系讲解**：不只说"A 调用了 B"，而要解释 *为什么* A 要调 B、这个调用在业务流程中承担什么角色、如果去掉会怎样
2. **数据流叙事**：选出 1-3 条关键数据流路径，用叙事方式描述数据从入口到出口经历了哪些变换，每一步为什么需要
3. **耦合与内聚分析**：哪些模块之间耦合过紧？哪些解耦做得好？有没有循环依赖或隐式依赖？
4. **架构决策点评**：当前架构做了哪些值得注意的取舍？有哪些潜在的改进方向？
5. **对新人的建议**：如果一个新工程师要修改这个项目，应该从哪里开始看？哪些地方容易踩坑？

请用中文输出，格式如下：

# 项目架构讲解

## 模块概览
（列出所有文件及其一句话职责）

## 跨文件调用关系

### [关系名称]
- **调用方** → **被调用方**
- **为什么需要这个调用**：...
- **数据如何流动**：...
- **耦合评估**：...

（重复以上结构，覆盖所有重要的跨文件关系）

## 关键数据流

### 数据流 1: [名称]
（叙事式描述）

## 架构评估
### 做得好的地方
### 可以改进的地方

## 新人上手指南

---

以下是项目中的所有源文件：

{all_files}
"""

LANG_TO_CODE_BLOCK = {
    "Python": "python",
    "JavaScript": "javascript",
    "JavaScript (React)": "jsx",
    "TypeScript": "typescript",
    "TypeScript (React)": "tsx",
    "Java": "java",
    "Go": "go",
    "Rust": "rust",
    "C": "c",
    "C/C++ Header": "c",
    "C++": "cpp",
    "C++ Header": "cpp",
    "Ruby": "ruby",
    "PHP": "php",
    "Kotlin": "kotlin",
    "Kotlin Script": "kotlin",
    "Swift": "swift",
    "C#": "csharp",
    "Scala": "scala",
    "R": "r",
    "Lua": "lua",
    "Shell": "bash",
    "Perl": "perl",
    "Dart": "dart",
    "Vue": "vue",
    "Svelte": "svelte",
}


def get_file_hash(filepath: Path) -> str:
    return hashlib.md5(filepath.read_bytes()).hexdigest()


def load_cache(cache_path: Path) -> dict:
    if cache_path.exists():
        return json.loads(cache_path.read_text(encoding="utf-8"))
    return {}


def save_cache(cache_path: Path, cache: dict):
    cache_path.write_text(json.dumps(cache, indent=2, ensure_ascii=False), encoding="utf-8")


def detect_language(filepath: Path) -> tuple[str, str]:
    ext = filepath.suffix.lower()
    lang = LANG_MAP.get(ext, "Unknown")
    code_block = LANG_TO_CODE_BLOCK.get(lang, ext.lstrip("."))
    return lang, code_block


def summarize_file(client: OpenAI, code: str, filename: str, language: str, lang_code: str, model: str) -> str:
    prompt = SUMMARY_PROMPT.format(filename=filename, code=code, language=language, lang_code=lang_code)
    response = client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.3,
        max_tokens=4096,
    )
    return response.choices[0].message.content


def generate_overview(client: OpenAI, source_files: list[Path], input_dir: Path, model: str) -> str:
    parts = []
    for filepath in source_files:
        rel_path = filepath.relative_to(input_dir)
        language, lang_code = detect_language(filepath)
        code = filepath.read_text(encoding="utf-8", errors="replace")
        parts.append(f"### 文件：{rel_path}（{language}）\n\n```{lang_code}\n{code}\n```")
    all_files = "\n\n---\n\n".join(parts)
    prompt = DEEP_PROMPT.format(all_files=all_files)
    response = client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.3,
        max_tokens=8192,
    )
    return response.choices[0].message.content


def main():
    parser = argparse.ArgumentParser(description="用 DeepSeek 为源代码文件生成结构化 Markdown 摘要（支持多语言）")
    parser.add_argument("input_dir", help="输入目录（包含源代码文件）")
    parser.add_argument("-o", "--output_dir", default=None, help="输出目录（默认：输入目录下的 summaries/）")
    parser.add_argument("--api-key", default=None, help="DeepSeek API Key（也可通过 DEEPSEEK_API_KEY 环境变量设置）")
    parser.add_argument("--base-url", default="https://api.deepseek.com", help="API base URL")
    parser.add_argument("--model", default="deepseek-chat", help="模型名称（默认 deepseek-chat）")
    parser.add_argument("--force", action="store_true", help="强制重新生成所有摘要（忽略缓存）")
    parser.add_argument("--ext", default=None, nargs="+",
                        help="要处理的文件扩展名（如 .py .js .go），默认处理所有支持的语言")
    parser.add_argument("--deep", action="store_true",
                        help="生成跨文件架构讲解（_overview.md），利用 DeepSeek 长上下文分析模块间关系")
    args = parser.parse_args()

    input_dir = Path(args.input_dir).resolve()
    if not input_dir.is_dir():
        print(f"错误：输入目录不存在: {input_dir}", file=sys.stderr)
        sys.exit(1)

    output_dir = Path(args.output_dir) if args.output_dir else input_dir / "summaries"
    output_dir.mkdir(parents=True, exist_ok=True)

    api_key = args.api_key or os.environ.get("DEEPSEEK_API_KEY")
    if not api_key:
        print("错误：请通过 --api-key 或环境变量 DEEPSEEK_API_KEY 提供 API Key", file=sys.stderr)
        sys.exit(1)

    client = OpenAI(api_key=api_key, base_url=args.base_url)

    cache_path = output_dir / ".summary_cache.json"
    cache = {} if args.force else load_cache(cache_path)

    extensions = args.ext if args.ext else DEFAULT_EXTENSIONS
    extensions = [e if e.startswith(".") else f".{e}" for e in extensions]

    source_files = sorted(
        f for f in input_dir.rglob("*")
        if f.suffix.lower() in extensions and f.is_file()
    )
    if not source_files:
        ext_str = ", ".join(extensions)
        print(f"未找到匹配的源文件（扩展名: {ext_str}）: {input_dir}")
        return

    lang_counts = {}
    for f in source_files:
        lang, _ = detect_language(f)
        lang_counts[lang] = lang_counts.get(lang, 0) + 1
    lang_summary = ", ".join(f"{lang} {cnt}个" for lang, cnt in sorted(lang_counts.items()))
    print(f"找到 {len(source_files)} 个源文件（{lang_summary}），开始生成摘要...\n")

    for i, filepath in enumerate(source_files, 1):
        rel_path = filepath.relative_to(input_dir)
        file_hash = get_file_hash(filepath)

        if str(rel_path) in cache and cache[str(rel_path)] == file_hash:
            print(f"[{i}/{len(source_files)}] 跳过（未修改）: {rel_path}")
            continue

        language, lang_code = detect_language(filepath)
        print(f"[{i}/{len(source_files)}] 正在处理 [{language}]: {rel_path} ...", end=" ", flush=True)

        code = filepath.read_text(encoding="utf-8", errors="replace")
        try:
            summary = summarize_file(client, code, filepath.name, language, lang_code, args.model)
        except Exception as e:
            print(f"失败: {e}")
            continue

        md_filename = rel_path.with_suffix(".md")
        md_path = output_dir / md_filename
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(summary, encoding="utf-8")

        cache[str(rel_path)] = file_hash
        save_cache(cache_path, cache)

        print("完成")

    if args.deep:
        print("\n正在生成跨文件架构讲解（_overview.md）...", end=" ", flush=True)
        try:
            overview = generate_overview(client, source_files, input_dir, args.model)
            overview_path = output_dir / "_overview.md"
            overview_path.write_text(overview, encoding="utf-8")
            print("完成")
        except Exception as e:
            print(f"失败: {e}")

    print(f"\n摘要已保存到: {output_dir}")


if __name__ == "__main__":
    main()
