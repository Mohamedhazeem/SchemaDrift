from __future__ import annotations

import argparse
import json
import math
import re
import sys
from dataclasses import dataclass
from pathlib import Path

_TOKEN = re.compile(r"[a-z0-9_]+")


@dataclass(frozen=True, slots=True)
class Document:
    id: str
    title: str
    body: str


@dataclass(frozen=True, slots=True)
class Query:
    id: str
    query: str
    relevant: frozenset[str]
    track: str


def _tokenize(text: str) -> list[str]:
    return _TOKEN.findall(text.lower())


def load_jsonl(path: Path) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def load_corpus(path: Path) -> list[Document]:
    return [
        Document(id=str(row["id"]), title=str(row["title"]), body=str(row["body"]))
        for row in load_jsonl(path)
    ]


def load_queries(path: Path) -> list[Query]:
    queries: list[Query] = []
    for row in load_jsonl(path):
        relevant = row["relevant"]
        if not isinstance(relevant, list):
            raise ValueError(f"query {row.get('id')!r}: 'relevant' must be a list")
        queries.append(
            Query(
                id=str(row["id"]),
                query=str(row["query"]),
                relevant=frozenset(str(item) for item in relevant),
                track=str(row.get("track", "general")),
            )
        )
    return queries


def _score(doc: Document, query_terms: list[str]) -> float:
    body_tokens = _tokenize(doc.body)
    title_tokens = _tokenize(doc.title)
    body_counts: dict[str, int] = {}
    for token in body_tokens:
        body_counts[token] = body_counts.get(token, 0) + 1
    title_counts: dict[str, int] = {}
    for token in title_tokens:
        title_counts[token] = title_counts.get(token, 0) + 1
    normalizer = math.sqrt(1 + len(body_tokens))
    score = 0.0
    for term in set(query_terms):
        score += body_counts.get(term, 0) / normalizer
        score += 2.0 * title_counts.get(term, 0)
    return score


def rank(query: str, corpus: list[Document], top_k: int) -> list[str]:
    terms = _tokenize(query)
    scored = sorted(
        ((doc.id, _score(doc, terms)) for doc in corpus),
        key=lambda item: (-item[1], item[0]),
    )
    return [doc_id for doc_id, score in scored[:top_k] if score > 0.0]


def _ndcg(ranked: list[str], relevant: frozenset[str], k: int) -> float:
    dcg = 0.0
    for index, doc_id in enumerate(ranked[:k]):
        if doc_id in relevant:
            dcg += 1.0 / math.log2(index + 2)
    ideal = sum(1.0 / math.log2(i + 2) for i in range(min(len(relevant), k)))
    return dcg / ideal if ideal > 0 else 1.0


def evaluate(
    queries: list[Query], corpus: list[Document], top_k: int
) -> tuple[float, float, float, list[tuple[str, float]], dict[str, float]]:
    recalls: list[float] = []
    reciprocal_ranks: list[float] = []
    ndcgs: list[float] = []
    per_query: list[tuple[str, float]] = []
    track_recalls: dict[str, list[float]] = {}
    for query in queries:
        ranked = rank(query.query, corpus, top_k)
        hits = len(set(ranked) & query.relevant)
        recall = hits / len(query.relevant) if query.relevant else 1.0
        recalls.append(recall)
        first_hit = next((i for i, doc_id in enumerate(ranked) if doc_id in query.relevant), None)
        reciprocal_ranks.append(1.0 / (first_hit + 1) if first_hit is not None else 0.0)
        ndcgs.append(_ndcg(ranked, query.relevant, top_k))
        per_query.append((query.id, recall))
        track_recalls.setdefault(query.track, []).append(recall)
    mean_recall = sum(recalls) / len(recalls) if recalls else 0.0
    mrr = sum(reciprocal_ranks) / len(reciprocal_ranks) if reciprocal_ranks else 0.0
    mean_ndcg = sum(ndcgs) / len(ndcgs) if ndcgs else 0.0
    per_track = {track: sum(values) / len(values) for track, values in track_recalls.items()}
    return mean_recall, mrr, mean_ndcg, per_query, per_track


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m schemadrift_eval.retrieval",
        description="Offline deterministic retrieval evaluation (recall@k, MRR).",
    )
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--fail-on-threshold", action="store_true")
    parser.add_argument("--threshold", type=float, default=1.0)
    args = parser.parse_args(argv)
    if not 0.0 <= args.threshold <= 1.0:
        print("--threshold must be between 0.0 and 1.0", file=sys.stderr)
        return 2
    try:
        corpus = load_corpus(args.dataset / "corpus.jsonl")
        queries = load_queries(args.dataset / "queries.jsonl")
    except (OSError, ValueError, KeyError) as exc:
        print(f"cannot load dataset {args.dataset}: {exc}", file=sys.stderr)
        return 2
    if not corpus or not queries:
        print(f"empty corpus or queries in {args.dataset}", file=sys.stderr)
        return 2
    mean_recall, mrr, mean_ndcg, per_query, per_track = evaluate(queries, corpus, args.top_k)
    for case_id, recall in per_query:
        print(f"{'PASS' if recall >= 1.0 else 'MISS'} {case_id} recall@{args.top_k}={recall:.2f}")
    print(f"queries={len(queries)} corpus={len(corpus)} top_k={args.top_k}")
    print(f"mean_recall={mean_recall:.3f} mrr={mrr:.3f} ndcg@{args.top_k}={mean_ndcg:.3f}")
    for track in sorted(per_track):
        print(f"track={track} recall={per_track[track]:.3f}")
    if args.fail_on_threshold:
        return 0 if mean_recall >= args.threshold else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
