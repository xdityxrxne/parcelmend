"""Policy search: vector similarity and keyword search, merged by reciprocal rank.

The default embedding is a local feature-hashing vector (words plus character
trigrams). It is lexical, not semantic, but needs no key or model download and is
enough for a 25-section handbook. Set EMBEDDING_MODEL to use a hosted model.
"""

import asyncio
import hashlib
import math
import re
from collections import Counter
from dataclasses import asdict, dataclass
from functools import lru_cache
from itertools import zip_longest
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from .config import get_settings
from .db import tx
from .models import PolicyChunk

POLICY_DIR = Path(__file__).parent / "policies"
LOCAL_DIMS = 512
STOP = set("a an and are as at be but by can do for from had has have how i if in is it its me my of on or our "
           "so that the their they this to us was we were what when where will with you your".split())  # fmt: skip


@dataclass(frozen=True)
class Passage:
    id: str
    title: str
    heading: str
    body: str

    def public(self) -> dict[str, Any]:
        return asdict(self)


def load_policies() -> list[Passage]:
    passages = []
    for path in sorted(POLICY_DIR.glob("*.md")):
        title, *sections = re.split(r"^#{1,2} ", path.read_text(), flags=re.M)[1:]
        for number, section in enumerate(sections, 1):
            heading, _, body = section.partition("\n")
            passages.append(Passage(f"{path.stem}#{number}", title.strip(), heading.strip(), body.strip()))
    return passages


def _words(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return [re.sub(r"(ing|ed|es|s)$", "", w) if len(w) > 4 else w for w in words if w not in STOP]


def _features(text: str) -> Counter[str]:
    features: Counter[str] = Counter()
    for word in _words(text):
        features[f"w:{word}"] += 3
        padded = f"^{word}$"
        features.update(f"t:{padded[i : i + 3]}" for i in range(len(padded) - 2))
    return features


@lru_cache
def _rarity() -> tuple[int, dict[str, int]]:
    """How many handbook sections use each feature. "Refund" is everywhere, "warranty" is not."""
    passages = load_policies()
    seen = Counter(f for p in passages for f in _features(f"{p.title}. {p.heading}. {p.body}"))
    return len(passages), dict(seen)


def embed_local(text: str) -> list[float]:
    total, seen = _rarity()
    vector = [0.0] * LOCAL_DIMS
    for feature, count in _features(text).items():
        digest = int.from_bytes(hashlib.blake2b(feature.encode(), digest_size=8).digest())
        weight = (1 + math.log(count)) * math.log(1 + total / (1 + seen.get(feature, 0)))
        vector[digest % LOCAL_DIMS] += math.copysign(weight, 1 if digest >> 63 else -1)
    norm = math.sqrt(sum(v * v for v in vector)) or 1.0
    return [v / norm for v in vector]


async def embed(texts: list[str]) -> list[list[float]]:
    model = get_settings().embedding_model
    if model == "local":
        return [embed_local(t) for t in texts]
    from langchain.embeddings import init_embeddings

    client = await asyncio.to_thread(init_embeddings, model)
    return await client.aembed_documents(texts)


async def index_policies() -> int:
    """Rebuild the policy index. Runs at start-up, so documents and vectors never drift apart."""
    passages = load_policies()
    vectors = await embed([f"{p.title}. {p.heading}. {p.body}" for p in passages])
    async with tx() as db:
        await db.execute(delete(PolicyChunk))
        await db.execute(
            insert(PolicyChunk),
            [
                {"id": p.id, "doc_title": p.title, "heading": p.heading, "body": p.body, "embedding": v}
                for p, v in zip(passages, vectors, strict=True)
            ],
        )
    return len(passages)


async def search(*queries: str, limit: int = 6) -> list[Passage]:
    """The best passages for each query in turn, so that no query's top hit is crowded out by another's."""
    vectors = await embed(list(queries))
    async with tx() as db:
        rankings = [await _rank(db, q, v) for q, v in zip(queries, vectors, strict=True)]
        taken = [chunk_id for row in zip_longest(*rankings) for chunk_id in row if chunk_id]
        best = list(dict.fromkeys(taken))[:limit]
        rows = {c.id: c for c in await db.scalars(select(PolicyChunk).where(PolicyChunk.id.in_(best)))}
    return [Passage(c.id, c.doc_title, c.heading, c.body) for c in (rows[i] for i in best)]


async def _rank(db: AsyncSession, query: str, vector: list[float]) -> list[str]:
    """Meaning and keywords each give a ranking. A passage near the top of both wins."""
    by_vector = await db.scalars(
        select(PolicyChunk.id).order_by(PolicyChunk.embedding.cosine_distance(vector)).limit(10)
    )
    rankings = [list(by_vector)]
    if words := sorted(set(re.findall(r"[a-z0-9]+", query.lower())) - STOP):
        tsquery = func.to_tsquery("english", " | ".join(words))
        by_words = await db.scalars(
            select(PolicyChunk.id)
            .where(PolicyChunk.tsv.op("@@")(tsquery))
            .order_by(func.ts_rank_cd(PolicyChunk.tsv, tsquery).desc(), PolicyChunk.id)
            .limit(10)
        )
        rankings.append(list(by_words))
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, chunk_id in enumerate(ranking):
            scores[chunk_id] = scores.get(chunk_id, 0) + 1 / (60 + rank)
    return sorted(scores, key=lambda c: -scores[c])
