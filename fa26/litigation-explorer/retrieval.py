from collections import defaultdict
from itertools import islice
import re
import time

from evidence import LEXICAL_PHRASES, assess, assess_passage, interpret, normalize
from inference import LocalModel, cross_encoder

rerank_model = LocalModel(cross_encoder)
STOP_WORDS = set(
    "a an the to of in during their his her with by from for because and or using its".split()
)


def diverse_hits(rows, case_limit, per_case, diagnostics=None, source=None):
    counts = {}
    hits = []
    seen = set()
    for rid, score, cid in rows:
        if rid in seen:
            continue
        seen.add(rid)
        count = counts.get(cid, 0)
        if (count == 0 and len(counts) >= case_limit) or count >= per_case:
            if diagnostics is not None and cid == diagnostics.get("trace_case_id"):
                drops = diagnostics.setdefault(f"{source}_trace_dropped", {})
                reason = "passage cap" if count else "case budget"
                drops[reason] = drops.get(reason, 0) + 1
            continue
        counts[cid] = count + 1
        hits.append((rid, score, cid))
    return hits


def keyword_hits(connection, query, intent, limit, per_case, diagnostics):
    terms = re.findall(r"\w+", query.lower())[:24]
    if not terms:
        return []
    phrases = dict.fromkeys(
        phrase
        for issue in intent["issues"]
        for phrase in LEXICAL_PHRASES.get(issue, ())
    )
    sql = """select search.rowid,-bm25(search) score,p.case_id from search
             join v3.passage p on p.rowid=search.rowid
             join eligible e on e.case_id=p.case_id
             where search match ? and p.duplicate_of is null and p.procedural=0
             order by bm25(search),search.rowid"""
    focus = [f'"{phrase}"' for phrase in phrases]
    all_terms = " AND ".join(f'"{term}"' for term in terms if term not in STOP_WORDS)
    broad = " OR ".join(
        f'"{term}"' for term in dict.fromkeys(terms) if term not in STOP_WORDS
    )

    def rows():
        for expression in dict.fromkeys(
            filter(None, (all_terms, " OR ".join(focus), broad))
        ):
            yield from connection.execute(sql, (expression,))

    return diverse_hits(rows(), limit, per_case, diagnostics, "keyword")


def fuse(sources, passages):
    scores = defaultdict(float)
    cases = defaultdict(dict)
    ranks = {}
    seen_by_case = defaultdict(dict)
    for source, hits in sources.items():
        ranks[source] = {}
        for rid, _, cid in hits:
            if rid not in passages or passages[rid]["duplicate_of"] is not None:
                continue
            if cid not in ranks[source]:
                ranks[source][cid] = len(ranks[source]) + 1
                scores[cid] += 1 / (60 + ranks[source][cid])
            key = normalize(passages[rid]["text"]).casefold()
            canonical = seen_by_case[cid].setdefault(key, rid)
            cases[cid][canonical] = cases[cid].get(canonical, 0) + 1
    return scores, cases, ranks


def rank_cases(
    query, intent, sources, passages, per_case, rerank_limit, batch_size, diagnostics
):
    started = time.perf_counter()
    scores, cases, ranks = fuse(sources, passages)
    trace_id = diagnostics.get("trace_case_id") if diagnostics is not None else None
    if diagnostics is not None:
        diagnostics.update(
            deduplicated_passages=sum(map(len, cases.values())),
            fused_cases=len(cases),
            source_cases={source: len(rank) for source, rank in ranks.items()},
            source_passages={source: len(hits) for source, hits in sources.items()},
            trace_retrieved_passages=(
                {
                    source: [rid for rid, _, cid in hits if cid == trace_id]
                    for source, hits in sources.items()
                }
                if trace_id
                else None
            ),
            trace_source_ranks=(
                {source: rank.get(trace_id) for source, rank in ranks.items()}
                if trace_id
                else None
            ),
        )
    for cid, candidates in cases.items():

        def priority(rid):
            kind, concepts, contextual, _ = assess_passage(intent, passages[rid])
            return (
                len(concepts & set(intent["essential"])),
                contextual,
                not passages[rid]["procedural"],
                passages[rid]["source"] != "case metadata",
                candidates[rid],
            )

        cases[cid] = sorted(candidates, key=priority, reverse=True)[:per_case]
    ranked_cases = sorted(scores, key=lambda cid: (-scores[cid], cid))
    fused_rank = ranked_cases.index(trace_id) + 1 if trace_id in cases else None
    # One passage per case first. Further passes use only the remaining inference budget.
    pairs = (
        (cid, cases[cid][i])
        for i in range(per_case)
        for cid in ranked_cases
        if i < len(cases[cid])
    )
    selected = list(islice(pairs, rerank_limit))
    if diagnostics is not None:
        diagnostics["timings_ms"]["fusion_and_passage_selection_ms"] = round(
            (time.perf_counter() - started) * 1000, 2
        )
        diagnostics["trace_retained_passages"] = cases.get(trace_id)
    rerank_ms = None
    active = False
    error = None
    model_ranks = {}
    if selected:
        started = time.perf_counter()
        try:
            predictions = rerank_model.run(
                "predict",
                [(query, passages[rid]["text"]) for _, rid in selected],
                batch_size=batch_size,
                show_progress_bar=False,
            )
            for rank, i in enumerate(
                sorted(
                    range(len(selected)),
                    key=lambda i: float(predictions[i]),
                    reverse=True,
                ),
                1,
            ):
                cid, rid = selected[i]
                if cid not in model_ranks:
                    model_ranks[cid] = rank
                    scores[cid] += 1 / (60 + rank)
                passages[rid]["rerank_rank"] = rank
            active = True
        except Exception as exc:
            error = str(exc)
        rerank_ms = round((time.perf_counter() - started) * 1000, 2)
    started = time.perf_counter()
    result = {}
    categories = defaultdict(int)
    for cid, entries in cases.items():
        evidence = [passages[rid] for rid in entries]
        assessment = assess(intent, evidence)
        category = assessment["category"]
        categories[category] += 1
        evidence.sort(
            key=lambda p: (-len(p["supported_concepts"]), p.get("rerank_rank", 10**9))
        )
        result[cid] = (scores[cid], category, evidence, assessment)
    if diagnostics is not None:
        diagnostics["timings_ms"]["rerank_ms"] = rerank_ms
        diagnostics["timings_ms"]["validation_ms"] = round(
            (time.perf_counter() - started) * 1000, 2
        )
        diagnostics.update(
            rerank_selected_passages=len(selected),
            rerank_selected_cases=len({cid for cid, _ in selected}),
            validation_categories=dict(categories),
            validation_rejected=categories["insufficient"],
            validation_downgraded=categories["related"] + categories["broad"],
            trace_fused_rank=fused_rank,
            trace_rerank_rank=model_ranks.get(trace_id),
            trace_rerank_selected=sum(cid == trace_id for cid, _ in selected),
            trace_assessment=result[trace_id][3] if trace_id in result else None,
        )
    return result, {
        "rerank_ms": rerank_ms,
        "reranking_active": active,
        "reranker_error": error,
        "rerank_device": rerank_model.device if active else None,
        "rerank_device_fallback": rerank_model.fallback if active else None,
        "reranking_status": (
            "ran"
            if active
            else "fallback" if error else "off" if not rerank_limit else "no candidates"
        ),
    }
