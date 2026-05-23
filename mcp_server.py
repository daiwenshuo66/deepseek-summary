"""
DeepSeek Summary MCP Server
为 AI agent 提供代码摘要生成能力
"""

import os
from pathlib import Path

from mcp.server.fastmcp import FastMCP
from openai import OpenAI

from summarize import (
    DEFAULT_EXTENSIONS,
    DEEP_PROMPT,
    SUMMARY_PROMPT,
    detect_language,
    get_file_hash,
    load_cache,
    save_cache,
)

mcp = FastMCP(
    "deepseek-summary",
    instructions="利用 DeepSeek 长上下文为代码项目生成结构化摘要 / Generate structured code summaries using DeepSeek's long context window",
)


def _get_client() -> OpenAI:
    api_key = os.environ.get("DEEPSEEK_API_KEY")
    if not api_key:
        raise ValueError("请设置环境变量 DEEPSEEK_API_KEY")
    base_url = os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
    return OpenAI(api_key=api_key, base_url=base_url)


def _get_model() -> str:
    return os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")


def _collect_sources(project_dir: Path, extensions: list[str]) -> list[Path]:
    return sorted(
        f for f in project_dir.rglob("*")
        if f.suffix.lower() in extensions and f.is_file()
    )


@mcp.tool()
def summarize_project(
    project_dir: str,
    output_dir: str | None = None,
    extensions: list[str] | None = None,
    force: bool = False,
) -> str:
    """为项目中的每个源文件生成结构化 Markdown 摘要。

    Generate structured Markdown summaries for each source file in a project.
    Summaries include: module responsibilities, exported APIs, function signatures,
    internal design decisions.

    Args:
        project_dir: 源码目录路径 / Path to source code directory
        output_dir: 输出目录（默认 project_dir/summaries/）/ Output directory
        extensions: 文件扩展名列表（如 [".py", ".ts"]）/ File extensions to process
        force: 是否忽略缓存强制重新生成 / Force regenerate, ignore cache
    """
    input_path = Path(project_dir).resolve()
    if not input_path.is_dir():
        return f"错误：目录不存在 {input_path}"

    out_path = Path(output_dir) if output_dir else input_path / "summaries"
    out_path.mkdir(parents=True, exist_ok=True)

    exts = extensions if extensions else DEFAULT_EXTENSIONS
    exts = [e if e.startswith(".") else f".{e}" for e in exts]

    source_files = _collect_sources(input_path, exts)
    if not source_files:
        return f"未找到匹配的源文件（扩展名: {', '.join(exts)}）"

    client = _get_client()
    model = _get_model()
    cache_path = out_path / ".summary_cache.json"
    cache = {} if force else load_cache(cache_path)

    results = []
    for filepath in source_files:
        rel_path = filepath.relative_to(input_path)
        file_hash = get_file_hash(filepath)

        if str(rel_path) in cache and cache[str(rel_path)] == file_hash:
            results.append(f"跳过（未修改）: {rel_path}")
            continue

        language, lang_code = detect_language(filepath)
        code = filepath.read_text(encoding="utf-8", errors="replace")
        prompt = SUMMARY_PROMPT.format(
            filename=filepath.name, code=code, language=language, lang_code=lang_code
        )

        try:
            response = client.chat.completions.create(
                model=model,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.3,
                max_tokens=4096,
            )
            summary = response.choices[0].message.content
        except Exception as e:
            results.append(f"失败: {rel_path} — {e}")
            continue

        md_path = out_path / rel_path.with_suffix(".md")
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(summary, encoding="utf-8")

        cache[str(rel_path)] = file_hash
        save_cache(cache_path, cache)
        results.append(f"完成: {rel_path}")

    return f"摘要已保存到 {out_path}\n\n" + "\n".join(results)


@mcp.tool()
def deep_analyze(
    project_dir: str,
    output_dir: str | None = None,
    extensions: list[str] | None = None,
) -> str:
    """生成跨文件架构讲解：模块关系（为什么A调B）、数据流叙事、耦合分析、新人指南。

    Generate cross-file architecture narrative: why modules call each other,
    data flow stories, coupling analysis, onboarding guide.
    This goes beyond what an IDE can show — it explains the WHY, not just the WHAT.

    Args:
        project_dir: 源码目录路径 / Path to source code directory
        output_dir: 输出目录（默认 project_dir/summaries/）/ Output directory
        extensions: 文件扩展名列表 / File extensions to process
    """
    input_path = Path(project_dir).resolve()
    if not input_path.is_dir():
        return f"错误：目录不存在 {input_path}"

    out_path = Path(output_dir) if output_dir else input_path / "summaries"
    out_path.mkdir(parents=True, exist_ok=True)

    exts = extensions if extensions else DEFAULT_EXTENSIONS
    exts = [e if e.startswith(".") else f".{e}" for e in exts]

    source_files = _collect_sources(input_path, exts)
    if not source_files:
        return f"未找到匹配的源文件（扩展名: {', '.join(exts)}）"

    parts = []
    for filepath in source_files:
        rel_path = filepath.relative_to(input_path)
        language, lang_code = detect_language(filepath)
        code = filepath.read_text(encoding="utf-8", errors="replace")
        parts.append(f"### 文件：{rel_path}（{language}）\n\n```{lang_code}\n{code}\n```")

    all_files = "\n\n---\n\n".join(parts)
    prompt = DEEP_PROMPT.format(all_files=all_files)

    client = _get_client()
    model = _get_model()

    try:
        response = client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.3,
            max_tokens=8192,
        )
        overview = response.choices[0].message.content
    except Exception as e:
        return f"生成失败: {e}"

    overview_path = out_path / "_overview.md"
    overview_path.write_text(overview, encoding="utf-8")
    return f"架构讲解已保存到 {overview_path}\n\n{overview[:500]}..."


@mcp.tool()
def read_summary(
    project_dir: str,
    filename: str,
    output_dir: str | None = None,
) -> str:
    """读取已生成的摘要文件内容，方便 agent 直接获取某个文件的摘要。

    Read a previously generated summary file.

    Args:
        project_dir: 项目目录 / Project directory
        filename: 源文件名（如 main.py）/ Source filename (e.g., main.py)
        output_dir: 摘要输出目录 / Summary output directory
    """
    input_path = Path(project_dir).resolve()
    out_path = Path(output_dir) if output_dir else input_path / "summaries"
    md_name = Path(filename).with_suffix(".md")
    md_path = out_path / md_name

    if not md_path.exists():
        overview = out_path / "_overview.md"
        available = [f.name for f in out_path.glob("*.md")] if out_path.exists() else []
        return f"摘要不存在: {md_path}\n可用文件: {available}"

    return md_path.read_text(encoding="utf-8")


if __name__ == "__main__":
    mcp.run()
