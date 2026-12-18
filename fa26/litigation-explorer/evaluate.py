"""Run reproducible local retrieval comparisons and score human annotations."""

import argparse
from collections import defaultdict
from contextlib import closing
import csv
import json
import math
from pathlib import Path
from statistics import mean
import time

from fastapi.testclient import TestClient

from app import app, db
from evidence import assess, assess_passage, interpret

BASE = Path(__file__).parent
MODES = [("keyword", 0), ("semantic", 0), ("hybrid", 0), ("hybrid", 80)]
CUTOFFS = (5, 10, 20)
RELEVANT = 2
DEFAULT_POOL = BASE / "review_pool_v31.csv"


def read_csv(path):
    with path.open(newline="") as file:
        return list(csv.DictReader(file))


def write_csv(path, fields, rows):
    with path.open("x", newline="") as file:
        writer = csv.DictWriter(file, fields)
        writer.writeheader()
        writer.writerows(rows)


def benchmark():
    return json.loads((BASE / "benchmark_queries.json").read_text())


def key_for(item):
    return item["id"]


def annotation_rows(keys, queries):
    with closing(db()) as connection:
        for query_id, cid in sorted(keys):
            query = queries[query_id]["query"]
            intent = interpret(query)
            records = connection.execute(
                "select case_number,title,municipality from cases where case_id=? order by id",
                (cid,),
            ).fetchall()
            evidence = [
                dict(r)
                for r in connection.execute(
                    """select s.rowid,s.date,s.source,s.text,p.procedural
                   from v3.passage p join search s on s.rowid=p.rowid
                   where p.case_id=? and p.duplicate_of is null order by s.rowid""",
                    (cid,),
                )
            ]

            def priority(passage):
                _, supported, contextual, _ = assess_passage(intent, passage)
                words = set(query.lower().split())
                overlap = len(words.intersection(passage["text"].lower().split()))
                return (
                    len(supported & set(intent["essential"])),
                    contextual,
                    overlap,
                    not passage["procedural"],
                )

            best = sorted(evidence, key=priority, reverse=True)[:8]
            assessment = assess(intent, best)
            yield {
                "query_id": query_id,
                "query": query,
                "case_id": cid,
                "case_number": records[0]["case_number"] if records else "",
                "municipality": " | ".join(
                    sorted({row["municipality"] for row in records})
                ),
                "title": records[0]["title"] if records else "",
                "best_supporting_passages": "\n\n".join(p["text"] for p in best[:3]),
                "passage_dates": " | ".join(p["date"] or "" for p in best[:3]),
                "additional_docket_evidence": "\n\n".join(
                    f"{p['date'] or 'Undated'} — {p['text']}" for p in best[3:]
                ),
                "essential_concepts": " | ".join(intent["essential"]),
                "optional_concepts": " | ".join(intent["optional"]),
                "supported_concepts": " | ".join(assessment["supported"]),
                "unsupported_concepts": " | ".join(assessment["unsupported"]),
                "label": "",
                "annotation_notes": "",
            }


def pool(path, max_queries=None, baseline=BASE / "review_pool.csv"):
    manifest_path = path.with_suffix(".json")
    annotation_path = path.with_name(path.stem + "_annotations.csv")
    for target in (path, manifest_path, annotation_path):
        if target.exists():
            raise FileExistsError(f"Choose a new pool path: {target}")
    queries = benchmark()[:max_queries]
    if not queries:
        raise ValueError("Choose at least one benchmark query")
    by_id = {key_for(item): item for item in queries}
    query_ids = {item["query"]: key_for(item) for item in queries}
    baseline_rows = [row for row in read_csv(baseline) if row["query"] in query_ids]
    rows = {
        (query_ids[row["query"]], row["case_id"]): {"baseline": 1}
        for row in baseline_rows
    }
    for old in baseline_rows:
        entry = rows[(query_ids[old["query"]], old["case_id"])]
        for mode, rerank_limit in MODES:
            name = f"{mode}_{rerank_limit}_rank"
            entry[f"baseline_{name}"] = old.get(name, "")
    runs = []

    def search(client, item, mode, rerank_limit):
        params = {
            "q": item["query"],
            "mode": mode,
            "rerank_limit": rerank_limit,
            "include_broad": True,
            "sort": "relevance",
            "unique_cases": True,
            "diagnostics": True,
            **item.get("filters", {}),
            **({"trace_case": "1084CV02213"} if item["id"] == "q01" else {}),
        }
        started = time.perf_counter()
        response = client.get("/api/cases", params=params)
        response.raise_for_status()
        return response.json(), round((time.perf_counter() - started) * 1000, 2)

    with TestClient(app) as client:
        cold = []
        for mode, rerank_limit in MODES:
            data, latency = search(client, queries[0], mode, rerank_limit)
            cold.append(
                {
                    "mode": mode,
                    "rerank_limit": rerank_limit,
                    "api_ms": latency,
                    **data["info"],
                }
            )
        for item in queries:
            for mode, rerank_limit in MODES:
                data, latency = search(client, item, mode, rerank_limit)
                cases = data["rows"][:20]
                for rank, case in enumerate(cases, 1):
                    entry = rows.setdefault((key_for(item), case["case_id"]), {})
                    entry[f"{mode}_{rerank_limit}_rank"] = rank
                runs.append(
                    {
                        "query_id": key_for(item),
                        "mode": mode,
                        "rerank_limit": rerank_limit,
                        "api_ms": latency,
                        "retrieved_at_20": len(cases),
                        "categories": data["categories"],
                        "top_evidence": [
                            {
                                "case_number": case["case_number"],
                                "category": case["relevance"],
                                "passages": case["passages"][:1],
                            }
                            for case in cases[:3]
                        ],
                        **data["info"],
                    }
                )
                print(
                    key_for(item),
                    mode,
                    rerank_limit,
                    len(cases),
                    latency,
                    data["info"]["reranking_status"],
                    flush=True,
                )
    rank_fields = [f"{mode}_{limit}_rank" for mode, limit in MODES]
    write_csv(
        path,
        [
            "query_id",
            "case_id",
            "baseline",
            *rank_fields,
            *(f"baseline_{field}" for field in rank_fields),
        ],
        (dict(query_id=q, case_id=c, **r) for (q, c), r in sorted(rows.items())),
    )
    annotations = list(annotation_rows(rows, by_id))
    write_csv(annotation_path, list(annotations[0]), annotations)
    manifest_path.write_text(
        json.dumps(
            {
                "queries": queries,
                "initial_requests_in_execution_order": cold,
                "warm_runs": runs,
            },
            indent=2,
        )
    )
    print(
        f"Exported {len(rows)} unique query-case pairs to {path} and {annotation_path}"
    )


def metrics(ranking, judgments):
    """ranking maps actual ranks to case IDs. Missing result slots earn zero gain."""
    covered = sum(cid in judgments for cid in ranking.values())
    relevant = sum(judgments.get(cid, -1) >= RELEVANT for cid in ranking.values())
    result = {"judged": covered, "returned": len(ranking), "relevant_judged": relevant}
    if not judgments or covered != len(ranking):
        return result
    ideal = sorted(judgments.values(), reverse=True)
    first = min(
        (rank for rank, cid in ranking.items() if judgments[cid] >= RELEVANT),
        default=None,
    )
    result["mrr"] = 1 / first if first else 0.0
    for cutoff in CUTOFFS:
        top = [
            (rank, judgments[cid]) for rank, cid in ranking.items() if rank <= cutoff
        ]
        relevant_top = sum(label >= RELEVANT for _, label in top)
        result[f"precision@{cutoff}"] = relevant_top / cutoff
        result[f"returned_precision@{cutoff}"] = (
            relevant_top / len(top) if top else None
        )
        dcg = sum((2**label - 1) / math.log2(rank + 1) for rank, label in top)
        idcg = sum(
            (2**label - 1) / math.log2(rank + 1)
            for rank, label in enumerate(ideal[:cutoff], 1)
        )
        result[f"ndcg@{cutoff}"] = dcg / idcg if idcg else 0.0
    return result


def score(path, annotations):
    rows = read_csv(path)
    labels = {}
    for row in read_csv(annotations):
        value = row["label"].strip()
        key = row["query_id"], row["case_id"]
        if value:
            if value not in {"0", "1", "2", "3"} or key in labels:
                raise ValueError(f"Invalid or duplicate human judgment for {key}")
            labels[key] = int(value)
    by_query = defaultdict(list)
    for row in rows:
        by_query[row["query_id"]].append(row)
    manifest = json.loads(path.with_suffix(".json").read_text())
    print(
        f"Annotation coverage: {sum((r['query_id'], r['case_id']) in labels for r in rows)}/{len(rows)} pooled pairs"
    )
    for mode, limit in MODES:
        matching = [
            run
            for run in manifest["warm_runs"]
            if (run["mode"], run["rerank_limit"]) == (mode, limit)
        ]
        baseline_runs = [
            run
            for run in matching
            if any(row.get("baseline") for row in by_query[run["query_id"]])
        ]
        held_out = {
            item["id"] for item in manifest["queries"] if item["split"] == "held-out"
        }
        ranking_field = f"{mode}_{limit}_rank"
        comparisons = [
            ("all", ranking_field, matching),
            ("baseline queries", ranking_field, baseline_runs),
            ("baseline queries", f"baseline_{ranking_field}", baseline_runs),
            (
                "held-out",
                ranking_field,
                [r for r in matching if r["query_id"] in held_out],
            ),
        ]
        for split, field, runs in comparisons:
            if not runs:
                continue
            totals = []
            for run in runs:
                qid = run["query_id"]
                cases = by_query[qid]
                judged = {
                    row["case_id"]: labels[qid, row["case_id"]]
                    for row in cases
                    if (qid, row["case_id"]) in labels
                }
                ranking = {
                    int(row[field]): row["case_id"] for row in cases if row.get(field)
                }
                assessment = metrics(ranking, judged)
                if len(judged) != len(cases) or (
                    limit
                    and not field.startswith("baseline")
                    and not run["reranking_active"]
                ):
                    assessment = {
                        k: assessment[k]
                        for k in ("judged", "returned", "relevant_judged")
                    }
                totals.append(assessment)
            names = ["mrr"] + [
                f"{metric}@{k}"
                for k in CUTOFFS
                for metric in ("precision", "returned_precision", "ndcg")
            ]
            averages = {}
            for name in names:
                values = [row[name] for row in totals if row.get(name) is not None]
                averages[name] = mean(values) if values else None
            print(
                field,
                split,
                json.dumps(averages),
                f"fully scored queries={sum('mrr' in m for m in totals)}/{len(totals)}",
                f"judged results={sum(m['judged'] for m in totals)}/{sum(m['returned'] for m in totals)}",
                f"relevant judged results={sum(m['relevant_judged'] for m in totals)}",
            )
        for name in ("api_ms", "retrieval_ms", "rerank_ms"):
            values = [
                run[name]
                for run in matching
                if run.get(name) is not None
                and (name != "rerank_ms" or run["reranking_active"])
            ]
            if values:
                print(f"  mean warm {name}={mean(values):.2f} ({len(values)} runs)")
        diagnostics = [run["diagnostics"] for run in matching if run.get("diagnostics")]
        for name in ("eligible_cases", "fused_cases", "rerank_selected_cases"):
            values = [entry[name] for entry in diagnostics if name in entry]
            if values:
                print(f"  mean {name}={mean(values):.1f}")
        for source in ("keyword", "semantic"):
            values = [
                entry["source_cases"][source]
                for entry in diagnostics
                if source in entry.get("source_cases", {})
            ]
            if values:
                print(f"  mean {source} unique candidates={mean(values):.1f}")
        if limit:
            print(
                f"  reranked {sum(run['reranking_active'] for run in matching)}/{len(matching)} warm runs"
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("pool", "score"))
    parser.add_argument("--file", type=Path, default=DEFAULT_POOL)
    parser.add_argument("--max-queries", type=int)
    parser.add_argument("--annotations", type=Path)
    args = parser.parse_args()
    if args.action == "pool":
        pool(args.file, args.max_queries)
    else:
        score(
            args.file,
            args.annotations
            or args.file.with_name(args.file.stem + "_annotations.csv"),
        )
