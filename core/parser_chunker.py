#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
版面安全清洗 + Markdown 表格保留 + 父子块切分 + 元数据注入（Workstream B）

解决 RAG 超六成 Badcase 死于版面串行、表格破坏、页眉页脚污染与新旧版本混用的问题。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Tuple


@dataclass
class ChildChunk:
    chunk_id: str
    parent_id: str
    doc_id: str
    title: str
    version: str
    status: str  # "active" | "deprecated"
    effective_date: str
    section_path: str
    text: str
    parent_text: str
    has_table: bool = False
    metadata: Dict[str, str] = field(default_factory=dict)


HEADER_FOOTER_PATTERNS = [
    re.compile(r"^第\s*\d+\s*页\s*/\s*共\s*\d+\s*页\s*$"),
    re.compile(r"^Page\s+\d+\s+of\s+\d+\s*$", re.IGNORECASE),
    re.compile(r"^机密文件\s*[·\-|]?\s*内部资料严禁外传\s*$"),
    re.compile(r"^版权所有\s*©.*$"),
]


def clean_layout_text(raw_text: str) -> str:
    """去除页眉页脚噪声，保留 Markdown 表格与标题层级结构。"""
    cleaned_lines: List[str] = []
    for line in raw_text.splitlines():
        stripped = line.strip()
        if not stripped:
            cleaned_lines.append("")
            continue
        if any(pat.match(stripped) for pat in HEADER_FOOTER_PATTERNS):
            continue
        # 保留 Markdown 表格行与标题行，规整多余空格
        if stripped.startswith("|") or stripped.startswith("#"):
            cleaned_lines.append(stripped)
        else:
            cleaned_lines.append(re.sub(r"[ \t]{2,}", " ", stripped))
    # 合并连续空行
    text = "\n".join(cleaned_lines)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def split_sections_by_headings(cleaned_text: str, doc_title: str) -> List[Tuple[str, str]]:
    """按 Markdown 标题层级切分，保留每段的 section_path。"""
    sections: List[Tuple[str, str]] = []
    heading_stack: List[Tuple[int, str]] = [(0, doc_title)]
    buf: List[str] = []

    def flush() -> None:
        content = "\n".join(buf).strip()
        if content:
            path = " > ".join(h[1] for h in heading_stack)
            sections.append((path, content))

    for line in cleaned_text.splitlines():
        m = re.match(r"^(#{1,4})\s+(.*)$", line.strip())
        if m:
            flush()
            buf = []
            level = len(m.group(1))
            name = m.group(2).strip()
            while heading_stack and heading_stack[-1][0] >= level:
                heading_stack.pop()
            heading_stack.append((level, name))
        else:
            buf.append(line)
    flush()
    return sections


def _split_with_table_protection(text: str, max_chars: int, overlap: int) -> List[str]:
    """切分文本，但绝不把一个完整的 Markdown 表格从中间腰斩。"""
    blocks: List[str] = []
    cur_lines: List[str] = []
    in_table = False

    for line in text.splitlines():
        is_table_line = line.strip().startswith("|")
        if is_table_line and not in_table:
            if cur_lines:
                blocks.append("\n".join(cur_lines).strip())
                cur_lines = []
            in_table = True
            cur_lines.append(line)
        elif not is_table_line and in_table:
            blocks.append("\n".join(cur_lines).strip())
            cur_lines = [line] if line.strip() else []
            in_table = False
        else:
            cur_lines.append(line)
    if cur_lines:
        blocks.append("\n".join(cur_lines).strip())

    chunks: List[str] = []
    buf = ""
    for blk in blocks:
        if not blk:
            continue
        is_tbl = blk.startswith("|")
        if is_tbl:
            if buf:
                chunks.append(buf.strip())
                buf = ""
            chunks.append(blk)
            continue

        if len(buf) + len(blk) + 1 <= max_chars:
            buf = f"{buf}\n{blk}".strip() if buf else blk
        else:
            if buf:
                chunks.append(buf.strip())
            if len(blk) <= max_chars:
                # 加 10%-15% 重叠尾巴
                tail = buf[-overlap:] if overlap > 0 and buf else ""
                buf = f"{tail}{blk}".strip()
            else:
                step = max(1, max_chars - overlap)
                for start in range(0, len(blk), step):
                    piece = blk[start : start + max_chars].strip()
                    if piece:
                        chunks.append(piece)
                buf = ""
    if buf:
        chunks.append(buf.strip())
    return chunks


def build_parent_child_chunks(
    doc: Dict[str, str],
    child_size: int = 320,
    child_overlap: int = 40,
    parent_size: int = 1200,
) -> List[ChildChunk]:
    """对单份文档执行清洗 + 标题切分 + 父子块生成与元数据注入。"""
    cleaned = clean_layout_text(doc["content"])
    sections = split_sections_by_headings(cleaned, doc["title"])

    result: List[ChildChunk] = []
    p_idx = 0
    c_idx = 0

    for sec_path, sec_body in sections:
        parents = _split_with_table_protection(sec_body, max_chars=parent_size, overlap=80)
        for p_text in parents:
            p_idx += 1
            parent_id = f"{doc['doc_id']}_P{p_idx:02d}"
            children = _split_with_table_protection(p_text, max_chars=child_size, overlap=child_overlap)
            for c_text in children:
                c_idx += 1
                chunk_id = f"{doc['doc_id']}_C{c_idx:03d}"
                header_prefix = (
                    f"[文档:{doc['title']} | 版本:{doc['version']} | 状态:{doc['status']} | "
                    f"生效:{doc['effective_date']} | 章节:{sec_path}]\n"
                )
                result.append(
                    ChildChunk(
                        chunk_id=chunk_id,
                        parent_id=parent_id,
                        doc_id=doc["doc_id"],
                        title=doc["title"],
                        version=doc["version"],
                        status=doc["status"],
                        effective_date=doc["effective_date"],
                        section_path=sec_path,
                        text=header_prefix + c_text,
                        parent_text=header_prefix + p_text,
                        has_table=("|" in c_text and "---" in c_text),
                        metadata={
                            "doc_id": doc["doc_id"],
                            "version": doc["version"],
                            "status": doc["status"],
                            "effective_date": doc["effective_date"],
                            "section_path": sec_path,
                        },
                    )
                )
    return result
