from math import log2
from statistics import fmean

KS = (1, 3, 5, 10)
RANK_METRICS = ("recall", "precision", "ndcg", "hit_rate")


def dcg(grades: list[int]) -> float:
    return sum((2**grade - 1) / log2(rank + 1) for rank, grade in enumerate(grades, start=1))


def score(ranking: list[str | None], grades: dict[str, int]) -> dict | None:
    ideal = sorted((grade for grade in grades.values() if grade > 0), reverse=True)
    if not ideal:
        return None
    seen = set()
    ordered = []
    for passage in ranking:
        ordered.append(grades.get(passage, 0) if passage not in seen else 0)
        seen.add(passage)
    first_hit = next((rank for rank, grade in enumerate(ordered, start=1) if grade), None)
    result = {metric: {} for metric in RANK_METRICS}
    result["mrr"] = 1 / first_hit if first_hit else 0
    for k in KS:
        top = ordered[:k]
        hits = sum(grade > 0 for grade in top)
        key = str(k)
        result["recall"][key] = hits / len(ideal)
        result["precision"][key] = hits / k
        result["hit_rate"][key] = int(bool(hits))
        result["ndcg"][key] = dcg(top) / dcg(ideal[:k])
    return result


def aggregate(scores: list[dict | None]) -> dict | None:
    ranked = [item for item in scores if item is not None]
    if not ranked:
        return None
    result = {
        metric: {str(k): fmean(item[metric][str(k)] for item in ranked) for k in KS}
        for metric in RANK_METRICS
    }
    result["mrr"] = fmean(item["mrr"] for item in ranked)
    return result
