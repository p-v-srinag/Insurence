"""
hybrid_retriever.py — Dense (embedding) + BM25 sparse hybrid retrieval
======================================================================

Retrieves the most relevant policy clauses for a query (e.g., "ICD-10 code",
"Clause 4.1", "room rent cap", "consumables").

  * BM25 sparse index: pure-Python implementation, always works offline.
  * Dense embeddings: pluggable provider —
        - OpenAI-compatible/Gemini embedding if GEMINI_API_KEY is set
        - HuggingFace Inference API if HUGGINGFACE_API_KEY is set (sentence-transformers)
        - A pure hashing/character n-gram fallback (offline) so hybrid search
          always functions deterministically even without any network/key.
  * Hybrid fusion: reciprocal-rank fusion (RRF) of BM25 + dense scores.

Chunks are indexed once per document (in-memory) for the request lifecycle;
persistence to Qdrant/pgvector is optional and gated on availability.
"""

from __future__ import annotations

import hashlib
import math
import os
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

try:
    import httpx
except Exception:  # noqa: BLE001
    httpx = None

try:
    import sys, os as _os
    _dir = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
    if _dir not in sys.path:
        sys.path.insert(0, _dir)
    import env  # noqa: F401
    env.load_dotenv()
except Exception:  # noqa: BLE001
    pass

from rag.parser import Chunk  # noqa: E402


def _tokenize(text: str) -> List[str]:
    tokens = re.findall(r"[a-z0-9]+(?:[.-][a-z0-9]+)*", text.lower())
    return tokens


# ---------------------------------------------------------------------------
# BM25 (sparse) — offline, deterministic
# ---------------------------------------------------------------------------

AVG_DL_TARGET = 800.0


class BM25Index:
    def __init__(self, corpus: List[str]):
        self.k1 = 1.5
        self.b = 0.75
        self.doc_freqs: List[Counter] = []
        self.doc_len: List[int] = []
        self.avgdl = AVG_DL_TARGET
        self.df: Dict[str, int] = {}
        self.N = len(corpus)
        for doc in corpus:
            toks = _tokenize(doc)
            tf = Counter(toks)
            self.doc_freqs.append(tf)
            self.doc_len.append(len(toks))
            for t in set(toks):
                self.df[t] = self.df.get(t, 0) + 1
        if self.N:
            self.avgdl = sum(self.doc_len) / self.N
        self.idf: Dict[str, float] = {}
        for t, df_t in self.df.items():
            self.idf[t] = math.log(1 + (self.N - df_t + 0.5) / (df_t + 0.5))

    def score(self, query_tokens: List[str], doc_idx: int) -> float:
        doclen = self.doc_len[doc_idx]
        tf = self.doc_freqs[doc_idx]
        score = 0.0
        for t in query_tokens:
            if t in self.idf:
                f = tf.get(t, 0)
                score += self.idf[t] * (f * (self.k1 + 1)) / (
                    f + self.k1 * (1 - self.b + self.b * doclen / self.avgdl)
                )
        return score

    def search(self, query: str, k: int = 5) -> List[Tuple[int, float]]:
        qt = _tokenize(query)
        scored = [(i, self.score(qt, i)) for i in range(self.N)]
        scored.sort(key=lambda x: x[1], reverse=True)
        return [s for s in scored if s[1] > 0][:k]


# ---------------------------------------------------------------------------
# Dense embedding providers
# ---------------------------------------------------------------------------


def _hash_embedding(text: str, dim: int = 128) -> List[float]:
    vec = [0.0] * dim
    for i, tok in enumerate(_tokenize(text)):
        idx = int(hashlib.md5(tok.encode()).hexdigest(), 16) % dim
        vec[idx] += 1.0
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def _cosine(a: List[float], b: List[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    return dot


class DenseEmbedder:
    """
    Wraps remote embedding providers with an offline hashing fallback so the
    system is never blocked. Uses whatever key is present (GEMINI → HUGGINGFACE).
    """

    def __init__(self):
        self._cache: Dict[str, List[float]] = {}
        self.provider = "offline_hash"
        self.gemini_key = os.environ.get("GEMINI_API_KEY", "")
        self.hf_key = os.environ.get("HUGGINGFACE_API_KEY", "")
        self.hf_model = os.environ.get("HUGGINGFACE_EMBED_MODEL", "sentence-transformers/all-MiniLM-L6-v2")

    def embed(self, text: str) -> List[float]:
        key = hashlib.sha256(text.encode()).hexdigest()
        if key in self._cache:
            return self._cache[key]
        vec = None
        if self.gemini_key:
            try:
                vec = self._gemini(text)
            except Exception:  # noqa: BLE001
                vec = None
        if vec is None and self.hf_key:
            try:
                vec = self._huggingface(text)
            except Exception:  # noqa: BLE001
                vec = None
        if vec is None:
            vec = _hash_embedding(text)
        self._cache[key] = vec
        return vec

    def _gemini(self, text: str) -> List[float]:
        # Gemini historically lacked a vector embedding endpoint in the same
        # ergonomic form; route via text-embedding-004 if reachable.
        url = "https://generativelanguage.googleapis.com/v1beta/models/text-embedding-004:embedContent"
        payload = {"model": "models/text-embedding-004", "content": {"parts": [{"text": text[:12000]}]}}
        resp = httpx.post(url, params={"key": self.gemini_key}, json=payload, timeout=60)
        resp.raise_for_status()
        return resp.json()["embedding"]["values"]

    def _huggingface(self, text: str) -> List[float]:
        url = f"https://api-inference.huggingface.co/pipeline/feature-extraction/{self.hf_model}"
        resp = httpx.post(url, headers={"Authorization": f"Bearer {self.hf_key}"}, json={"inputs": text[:12000]}, timeout=60)
        resp.raise_for_status()
        data = resp.json()
        if isinstance(data, list) and data and isinstance(data[0], list):
            # (1, dim) shape
            return data[0]
        if isinstance(data, list):
            return data
        raise ValueError("Unexpected HF embedding response")


@dataclass
class RetrievedChunk:
    chunk: Chunk
    score: float
    source: str  # "bm25" | "dense" | "hybrid"

    @property
    def text(self) -> str:
        return self.chunk.text


class HybridRetriever:
    def __init__(self, chunks: List[Chunk]):
        self.chunks = chunks
        self.bm25 = BM25Index([c.text for c in chunks])
        self.embedder = DenseEmbedder()
        self._dense_cache: Optional[List[List[float]]] = None

    def _ensure_dense(self) -> List[List[float]]:
        if self._dense_cache is None:
            self._dense_cache = [self.embedder.embed(c.text) for c in self.chunks]
        return self._dense_cache

    def search(self, query: str, k: int = 6) -> List[RetrievedChunk]:
        # BM25
        bm25_hits = self.bm25.search(query, k=min(k * 3, len(self.chunks)))
        # Dense
        dense_vecs = self._ensure_dense()
        qvec = self.embedder.embed(query)
        dense_scores = [(i, _cosine(qvec, dense_vecs[i])) for i in range(len(dense_vecs))]
        dense_scores.sort(key=lambda x: x[1], reverse=True)
        dense_hits = dense_scores[: min(k * 3, len(self.chunks))]

        # RRF fusion
        def _rrf(ranked):
            return {i: 1.0 / (k_const + r) for r, (i, _) in enumerate(ranked)}

        kc = 60
        fused: Dict[int, float] = {}
        for i in _rrf(bm25_hits):
            fused[i] = fused.get(i, 0) + _rrf(bm25_hits)[i]
        dr = _rrf(dense_hits)
        for i in dr:
            fused[i] = fused.get(i, 0) + dr[i]

        ranked = sorted(fused.items(), key=lambda x: x[1], reverse=True)[:k]
        results = []
        for idx, fscore in ranked:
            dense_score = _cosine(qvec, dense_vecs[idx]) if self.chunks else 0
            results.append(
                RetrievedChunk(
                    chunk=self.chunks[idx],
                    score=round(fscore, 4),
                    source="hybrid",
                )
            )
        return results
