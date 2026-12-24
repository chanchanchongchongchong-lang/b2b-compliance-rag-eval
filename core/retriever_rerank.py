#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
混合检索（BM25 + 轻量字符/词袋 TF-IDF 向量）+ 版本硬过滤 + Rerank 重排（Workstream B）

特点：零重型第三方依赖，可在任意普通笔记本/面试现场离线秒级运行；
生产环境可直接平滑替换为 BGE-M3 向量 + Elasticsearch BM25 + BGE-Reranker。
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from parser_chunker import ChildChunk


def tokenize_zh_en(text: str, include_unigrams: bool = True) -> List[str]:
    """中英混合分词：英文/数字按词，中文按 2-gram（可选附带单字），兼顾召回与精确匹配。"""
    text_low = text.lower()
    en_nums = re.findall(r"[a-z0-9]+(?:[.\-_][a-z0-9]+)*", text_low)
    zh_seqs = re.findall(r"[\u4e00-\u9fff]+", text_low)
    tokens: List[str] = list(en_nums)
    for seq in zh_seqs:
        if len(seq) == 1:
            tokens.append(seq)
        else:
            for i in range(len(seq) - 1):
                tokens.append(seq[i : i + 2])
            if include_unigrams:
                # 补充长词首尾单字，提高短问句召回
                for ch in seq:
                    tokens.append(ch)
    return tokens


def build_tfidf_vectors(
    texts: List[str],
    include_unigrams: bool = True,
) -> Tuple[List[List[str]], List[Counter], Dict[str, float], List[Dict[str, float]], List[float]]:
    """公共轻量字符 2-gram TF-IDF 向量化工具（可供检索与缺陷查重共同复用）。"""
    doc_tokens: List[List[str]] = [tokenize_zh_en(t, include_unigrams=include_unigrams) for t in texts]
    doc_tf: List[Counter] = [Counter(toks) for toks in doc_tokens]

    df: Counter = Counter()
    for tf in doc_tf:
        for term in tf.keys():
            df[term] += 1

    n_docs = len(texts)
    idf: Dict[str, float] = {}
    for term, df_val in df.items():
        idf[term] = math.log((n_docs - df_val + 0.5) / (df_val + 0.5) + 1.0)

    doc_vecs: List[Dict[str, float]] = []
    doc_norms: List[float] = []
    for tf in doc_tf:
        vec = {t: (1.0 + math.log(cnt)) * idf.get(t, 0.0) for t, cnt in tf.items()}
        norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
        doc_vecs.append(vec)
        doc_norms.append(norm)

    return doc_tokens, doc_tf, idf, doc_vecs, doc_norms


def cosine_similarity_sparse(
    vec_a: Dict[str, float],
    norm_a: float,
    vec_b: Dict[str, float],
    norm_b: float,
) -> float:
    """计算两个稀疏 TF-IDF 向量的余弦相似度。"""
    if len(vec_a) > len(vec_b):
        vec_a, vec_b = vec_b, vec_a
    dot = 0.0
    for term, va in vec_a.items():
        vb = vec_b.get(term)
        if vb:
            dot += va * vb
    return dot / max(1e-12, norm_a * norm_b)


def compute_pairwise_tfidf_cosine(
    texts: List[str],
    include_unigrams: bool = False,
) -> List[List[float]]:
    """计算文本列表的两两字符 2-gram TF-IDF 余弦相似度矩阵（对称方阵，保留 4 位小数）。"""
    n = len(texts)
    if n == 0:
        return []
    _, _, _, vecs, norms = build_tfidf_vectors(texts, include_unigrams=include_unigrams)
    matrix: List[List[float]] = [[0.0] * n for _ in range(n)]
    for i in range(n):
        matrix[i][i] = 1.0
        for j in range(i + 1, n):
            sim = round(cosine_similarity_sparse(vecs[i], norms[i], vecs[j], norms[j]), 4)
            matrix[i][j] = sim
            matrix[j][i] = sim
    return matrix


@dataclass
class RetrievedItem:
    chunk: ChildChunk
    bm25_score: float
    vec_score: float
    rerank_score: float


class HybridComplianceRetriever:
    def __init__(self, chunks: List[ChildChunk]) -> None:
        self.chunks = chunks
        (
            self.doc_tokens,
            self.doc_tf,
            self.idf,
            self.doc_vecs,
            self.doc_norms,
        ) = build_tfidf_vectors([c.text for c in chunks], include_unigrams=True)
        self.doc_lens: List[int] = [len(toks) for toks in self.doc_tokens]
        self.avg_dl: float = sum(self.doc_lens) / max(1, len(self.doc_lens))
        self.df: Counter = Counter()
        for tf in self.doc_tf:
            for term in tf.keys():
                self.df[term] += 1

    def _bm25(self, q_tokens: List[str], idx: int, k1: float = 1.5, b: float = 0.75) -> float:
        tf = self.doc_tf[idx]
        dl = self.doc_lens[idx]
        score = 0.0
        for t in q_tokens:
            f = tf.get(t, 0)
            if f == 0:
                continue
            idf = self.idf.get(t, 0.0)
            denom = f + k1 * (1.0 - b + b * dl / max(1.0, self.avg_dl))
            score += idf * (f * (k1 + 1.0)) / max(1e-9, denom)
        return score

    def _cosine(self, q_vec: Dict[str, float], q_norm: float, idx: int) -> float:
        return cosine_similarity_sparse(q_vec, q_norm, self.doc_vecs[idx], self.doc_norms[idx])

    def _rerank(self, query: str, chunk: ChildChunk, raw_bm25: float, vec_score: float) -> float:
        """绝对分值重排：避免相对归一化把无关低分误抬高，兼顾语义、BM25绝对强度与表格/标题匹配。"""
        # 用饱和函数将绝对 BM25 映射到 [0, 1)，避免无关 query 靠 1 个停用字拿到 1.0
        bm25_abs = raw_bm25 / (raw_bm25 + 6.0)
        base = 0.50 * bm25_abs + 0.50 * vec_score

        # 2-gram 实词重叠率检查（防止无关问题靠“公司/多少/海外”单个高频字硬凑分）
        q_bigrams = [t for t in tokenize_zh_en(query) if len(t) >= 2]
        if q_bigrams:
            hit_bigrams = sum(1 for t in set(q_bigrams) if t in chunk.text.lower())
            bigram_ratio = hit_bigrams / len(set(q_bigrams))
        else:
            bigram_ratio = 0.0

        if bigram_ratio < 0.14:
            return round(base * 0.45 + 0.15 * bigram_ratio, 4)

        # 章节路径命中加分
        q_terms = set(re.findall(r"[\u4e00-\u9fff]{2,}|[a-zA-Z0-9]+", query.lower()))
        sec_low = chunk.section_path.lower()
        title_hits = sum(1 for t in q_terms if t in sec_low)
        bonus = min(0.18, title_hits * 0.06) + 0.25 * bigram_ratio

        # 问金额/天数/比例/SLA 时奖励表格块（仅当已有实质重叠时）
        if bigram_ratio >= 0.12 and chunk.has_table and re.search(r"多少|上限|比例|万元|天数|审批|权限|SLA|赔付|违约|期限|周期|留存", query):
            bonus += 0.08

        return round(base + bonus, 4)

    def search(
        self,
        query: str,
        top_k: int = 3,
        only_active: bool = True,
        version_filter: Optional[str] = None,
    ) -> List[RetrievedItem]:
        """执行版本硬过滤 -> 混合召回 -> 绝对分值 Rerank 重排。"""
        q_tokens = tokenize_zh_en(query)
        if not q_tokens:
            return []

        q_tf = Counter(q_tokens)
        q_vec = {t: (1.0 + math.log(cnt)) * self.idf.get(t, 0.0) for t, cnt in q_tf.items()}
        q_norm = math.sqrt(sum(v * v for v in q_vec.values())) or 1.0

        ranked: List[RetrievedItem] = []
        for idx, chunk in enumerate(self.chunks):
            if only_active and chunk.status != "active":
                continue
            if version_filter and chunk.version != version_filter:
                continue
            b_score = self._bm25(q_tokens, idx)
            v_score = self._cosine(q_vec, q_norm, idx)
            if b_score > 0 or v_score > 0:
                r_score = self._rerank(query, chunk, b_score, v_score)
                ranked.append(
                    RetrievedItem(
                        chunk=chunk,
                        bm25_score=round(b_score, 4),
                        vec_score=round(v_score, 4),
                        rerank_score=r_score,
                    )
                )

        ranked.sort(key=lambda x: x.rerank_score, reverse=True)
        return ranked[:top_k]
