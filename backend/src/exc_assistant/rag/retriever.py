"""BM25 + optional hybrid local-embedding runbook retriever.

Uses BM25Okapi by default (zero extra services). When ``EXC_EMBED_MODEL`` and
``OPENAI_API_BASE`` are configured (for example, local LM Studio serving
``text-embedding-nomic-embed-text-v1.5``), ``HybridRunbookRetriever`` fuses
BM25 and cosine-similarity rankings using Reciprocal Rank Fusion (RRF), and
falls back cleanly to pure BM25 if the embedding endpoint is unreachable.
"""

import json
import math
import os
import re
import urllib.error
import urllib.request

from rank_bm25 import BM25Okapi

from exc_assistant.models.labels import RunbookSection

_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")


def _tokenize(text: str) -> list[str]:
    return [t.lower() for t in _TOKEN_RE.findall(text)]


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def _embed_texts(
    texts: list[str],
    *,
    api_base: str,
    model: str,
    api_key: str = "lm-studio",
    timeout_s: float = 15.0,
) -> list[list[float]]:
    url = api_base.rstrip("/") + "/embeddings"
    payload = json.dumps({"model": model, "input": texts}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    items = sorted(data["data"], key=lambda row: row["index"])
    return [list(map(float, row["embedding"])) for row in items]


class BM25RunbookRetriever:
    """Exact-term friendly retriever over synthetic ops runbook sections."""

    def __init__(self, sections: list[RunbookSection]) -> None:
        self._sections = list(sections)
        corpus = [
            _tokenize(f"{s.section_id} {s.title} {' '.join(s.applicable_codes)} {s.text}")
            for s in self._sections
        ]
        self._bm25 = BM25Okapi(corpus) if corpus else None

    def retrieve(self, query: str, *, top_k: int = 3) -> list[RunbookSection]:
        if not self._bm25 or not self._sections:
            return []
        scores = self._bm25.get_scores(_tokenize(query))
        ranked = sorted(range(len(self._sections)), key=lambda idx: scores[idx], reverse=True)
        return [self._sections[i] for i in ranked[:top_k]]


class HybridRunbookRetriever(BM25RunbookRetriever):
    """BM25 + local OpenAI-compatible embedding retriever using Reciprocal Rank Fusion."""

    def __init__(
        self,
        sections: list[RunbookSection],
        *,
        embed_model: str | None = None,
        api_base: str | None = None,
        api_key: str | None = None,
        rrf_k: int = 60,
    ) -> None:
        super().__init__(sections)
        self.embed_model = embed_model if embed_model is not None else os.getenv("EXC_EMBED_MODEL", "").strip()
        self.api_base = api_base if api_base is not None else os.getenv("OPENAI_API_BASE", "").strip()
        self.api_key = api_key if api_key is not None else os.getenv("OPENAI_API_KEY", "lm-studio")
        self.rrf_k = rrf_k
        self._corpus_embeddings: list[list[float]] | None = None
        self._embed_failed = False

    @property
    def hybrid_enabled(self) -> bool:
        return bool(self.embed_model and self.api_base and not self._embed_failed)

    def _ensure_corpus_embeddings(self) -> bool:
        if self._corpus_embeddings is not None:
            return True
        if not self.hybrid_enabled or not self._sections:
            return False
        texts = [f"{s.section_id} {s.title} {' '.join(s.applicable_codes)} {s.text}" for s in self._sections]
        try:
            self._corpus_embeddings = _embed_texts(
                texts, api_base=self.api_base, model=self.embed_model, api_key=self.api_key
            )
            return True
        except (urllib.error.URLError, TimeoutError, KeyError, ValueError, OSError):
            self._embed_failed = True
            return False

    def retrieve(self, query: str, *, top_k: int = 3) -> list[RunbookSection]:
        if not self._bm25 or not self._sections:
            return []
        bm25_scores = self._bm25.get_scores(_tokenize(query))
        bm25_ranked = sorted(range(len(self._sections)), key=lambda idx: bm25_scores[idx], reverse=True)

        if not self._ensure_corpus_embeddings():
            return [self._sections[i] for i in bm25_ranked[:top_k]]

        try:
            q_vec = _embed_texts(
                [query], api_base=self.api_base, model=self.embed_model, api_key=self.api_key
            )[0]
        except (urllib.error.URLError, TimeoutError, KeyError, ValueError, OSError):
            self._embed_failed = True
            return [self._sections[i] for i in bm25_ranked[:top_k]]

        assert self._corpus_embeddings is not None
        vec_scores = [_cosine(q_vec, emb) for emb in self._corpus_embeddings]
        vec_ranked = sorted(range(len(self._sections)), key=lambda idx: vec_scores[idx], reverse=True)

        rrf_scores: dict[int, float] = {}
        for rank, idx in enumerate(bm25_ranked):
            rrf_scores[idx] = rrf_scores.get(idx, 0.0) + 1.0 / (self.rrf_k + rank + 1)
        for rank, idx in enumerate(vec_ranked):
            rrf_scores[idx] = rrf_scores.get(idx, 0.0) + 1.0 / (self.rrf_k + rank + 1)

        fused = sorted(range(len(self._sections)), key=lambda idx: rrf_scores[idx], reverse=True)
        return [self._sections[i] for i in fused[:top_k]]
