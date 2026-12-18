from collections import defaultdict
from contextlib import closing
from functools import lru_cache
from pathlib import Path
import re
import csv
import io
import json
import sqlite3
import time

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from auth import BasicAuthMiddleware, basic_auth_credentials
from evidence import GROUPS, interpret
from enrich_outcomes import attribute_outcomes
from retrieval import keyword_hits, rank_cases

BASE = Path(__file__).parent

app = FastAPI(title="Municipal Litigation Explorer")
app.add_middleware(BasicAuthMiddleware, credentials=basic_auth_credentials())


@lru_cache(maxsize=1)
def dor_codes():
    with (BASE / "municipalities.geojson").open() as file:
        features = json.load(file)["features"]
    return {
        feature["properties"]["municipality"]: feature["properties"]["dor_code"]
        for feature in features
    }


def db():
    connection = sqlite3.connect(f'file:{BASE / "explorer.sqlite"}?mode=ro', uri=True)
    try:
        connection.row_factory = sqlite3.Row
        if not (BASE / "explorer_v3.sqlite").exists():
            raise HTTPException(
                503, "Run python migrate_v3.py to create the V3 evidence index."
            )
        connection.execute(
            "attach database ? as v3", (f'file:{BASE / "explorer_v3.sqlite"}?mode=ro',)
        )
        return connection
    except BaseException:
        connection.close()
        raise


def conditions(
    municipality,
    role,
    start,
    end,
    selected_topics,
    type_,
    outcome,
    tier,
    topic_match="all",
):
    clauses = ["year between ? and ?"]
    values = [start, end]
    for field, value in [
        ("municipality", municipality),
        ("type", type_),
        ("outcome", outcome),
    ]:
        if value:
            clauses.append(f"{field}=?")
            values.append(value)
    if role in ("defendant", "plaintiff"):
        clauses.append(f"{role}=1")
    if selected_topics:
        placeholders = ",".join("?" for _ in selected_topics)
        topic_sql = f"select case_id from v3.topic_evidence where topic in ({placeholders}) and tier<=?"
        values.extend([*selected_topics, tier])
        if topic_match == "all":
            topic_sql += " group by case_id having count(distinct topic)=?"
            values.append(len(selected_topics))
        clauses.append(f"case_id in ({topic_sql})")
    return " and ".join(clauses), values


def get_passages(connection, rowids):
    if not rowids:
        return {}
    result = {}
    for start in range(0, len(rowids), 400):
        batch = rowids[start : start + 400]
        placeholders = ",".join("?" * len(batch))
        sql = f"""select s.rowid,s.case_id,s.source,s.date,s.text,p.procedural,p.duplicate_of
                  from search s join v3.passage p on p.rowid=s.rowid
                  where s.rowid in ({placeholders})"""
        for row in connection.execute(sql, batch):
            result[row["rowid"]] = dict(row)
    return result


def search_ids(
    connection, query, mode, limit, rerank_limit, per_case, batch_size, diagnostics
):
    started = time.perf_counter()
    exact = connection.execute(
        """select distinct case_id from cases where case_id in (select case_id from eligible)
           and (case_number=? collate nocase or title=? collate nocase)""",
        (query, query),
    ).fetchall()
    intent = interpret(query)
    info = {
        "mode": mode,
        "candidate_limit": limit,
        "passages_per_case": per_case,
        "query_concepts": intent,
        "bounded": not bool(exact),
        "semantic_error": None,
        "embedding_device": None,
    }
    case_number = bool(
        re.fullmatch(r"\d{4}[a-z]{2}\d{4,}|\d{2}\s+MISC\s+\d+", query, re.I)
    )
    if exact or case_number:
        info["bounded"] = False
        result = {}
        for (cid,) in exact:
            ids = [
                r[0]
                for r in connection.execute(
                    """select rowid from v3.passage where case_id=? and duplicate_of is null
                   order by procedural,rowid limit ?""",
                    (cid, per_case),
                )
            ]
            result[cid] = (
                1,
                "unassessed",
                list(get_passages(connection, ids).values()),
                {},
            )
        info.update(
            retrieval_ms=round((time.perf_counter() - started) * 1000, 2),
            rerank_ms=None,
            reranking_active=False,
            reranking_status="exact match",
        )
        return result, info

    sources = {}
    timings = {}
    if mode in ("keyword", "hybrid"):
        stage = time.perf_counter()
        sources["keyword"] = keyword_hits(
            connection, query, intent, limit, per_case, diagnostics
        )
        timings["keyword_ms"] = round((time.perf_counter() - stage) * 1000, 2)
    if mode in ("semantic", "hybrid"):
        stage = time.perf_counter()
        try:
            from semantic import encoder_model, retrieve_filtered

            eligible = dict(
                connection.execute(
                    """select p.rowid,p.case_id from v3.passage p join eligible e on e.case_id=p.case_id
                   where p.duplicate_of is null and p.procedural=0 order by p.rowid"""
                )
            )
            sources["semantic"] = retrieve_filtered(
                query, eligible, limit, per_case, diagnostics=diagnostics
            )
            info["embedding_device"] = encoder_model.device
            info["embedding_device_fallback"] = encoder_model.fallback
        except Exception as error:
            info["semantic_error"] = str(error)
            if mode == "semantic":
                raise HTTPException(
                    503, f"Semantic index unavailable: {error}"
                ) from error
        timings["semantic_ms"] = round((time.perf_counter() - stage) * 1000, 2)
    stage = time.perf_counter()
    passages = get_passages(
        connection,
        list(dict.fromkeys(rid for hits in sources.values() for rid, _, _ in hits)),
    )
    retrieval_ms = round((time.perf_counter() - started) * 1000, 2)
    timings["load_passages_ms"] = round((time.perf_counter() - stage) * 1000, 2)
    result, ranking = rank_cases(
        query,
        intent,
        sources,
        passages,
        per_case,
        rerank_limit if mode == "hybrid" else 0,
        batch_size,
        diagnostics,
    )
    if diagnostics is not None:
        diagnostics["timings_ms"].update(timings)
    info.update(ranking, retrieval_ms=retrieval_ms)
    return result, info


def run_search(
    connection,
    q,
    municipality,
    role,
    start,
    end,
    selected_topics,
    type_,
    outcome,
    tier,
    mode,
    limit,
    rerank_limit,
    include_broad,
    per_case,
    batch_size,
    diagnostics,
    trace_case,
    topic_match="all",
):
    started = time.perf_counter()
    clause, args = conditions(
        municipality,
        role,
        start,
        end,
        selected_topics,
        type_,
        outcome,
        tier,
        topic_match,
    )
    connection.execute(
        "create temp table eligible_records(id integer primary key, case_id text)"
    )
    connection.execute(
        f"insert into eligible_records select id,case_id from cases where {clause}",
        args,
    )
    connection.execute(
        "create index temp.eligible_records_case on eligible_records(case_id)"
    )
    connection.execute("create temp table eligible(case_id text primary key)")
    connection.execute(
        "insert into eligible select distinct case_id from eligible_records where case_id is not null"
    )
    count = connection.execute("select count(*) from eligible").fetchone()[0]
    if diagnostics is not None:
        diagnostics["timings_ms"] = {
            "filters_ms": round((time.perf_counter() - started) * 1000, 2)
        }
        diagnostics["eligible_cases"] = count
        diagnostics["eligible_indexed_passages"] = connection.execute(
            """select count(*) from v3.passage p join eligible e on p.case_id=e.case_id
               where p.duplicate_of is null"""
        ).fetchone()[0]
        if trace_case:
            case = connection.execute(
                "select case_id from cases where case_number=? collate nocase or case_id=? limit 1",
                (trace_case, trace_case),
            ).fetchone()
            cid = case[0] if case else None
            diagnostics["trace_case_id"] = cid
            diagnostics["trace_eligible"] = bool(
                cid
                and connection.execute(
                    "select 1 from eligible where case_id=?", (cid,)
                ).fetchone()
            )
            diagnostics["trace_duplicate_passages"] = connection.execute(
                "select count(*) from v3.passage where case_id=? and duplicate_of is not null",
                (cid,),
            ).fetchone()[0]
    evidence = {}
    info = {
        "bounded": False,
        "mode": mode,
        "reranking_active": False,
        "reranking_status": "off",
        "retrieval_ms": None,
        "rerank_ms": None,
    }
    if q.strip():
        evidence, info = search_ids(
            connection,
            q.strip(),
            mode,
            limit,
            rerank_limit,
            per_case,
            batch_size,
            diagnostics,
        )
        for cid, (score, category, _, _) in evidence.items():
            if category != "insufficient" and (
                include_broad or category in ("strong", "related", "unassessed")
            ):
                connection.execute(
                    "insert into selected select case_id,?,? from eligible where case_id=?",
                    (score, category, cid),
                )
    else:
        connection.execute(
            "insert into selected select case_id,0,'unassessed' from eligible"
        )
    connection.execute("""create temp table result_records(
               id integer primary key, case_id text, municipality text,
               year integer, category text, score real
           )""")
    connection.execute("""insert into result_records
           select c.id,r.case_id,c.municipality,c.year,s.category,s.score
           from eligible_records r join cases c on c.id=r.id
           join selected s on s.case_id=r.case_id""")
    connection.execute(
        """create temp view result_details as
           select c.*,r.score,r.category from result_records r join cases c on c.id=r.id"""
    )
    if diagnostics is not None:
        diagnostics["returned_records"] = connection.execute(
            "select count(*) from result_records"
        ).fetchone()[0]
        diagnostics["returned_cases"] = connection.execute(
            "select count(distinct case_id) from result_records"
        ).fetchone()[0]
        if trace_case:
            diagnostics["trace_returned"] = bool(
                connection.execute(
                    "select 1 from result_records where case_id=?",
                    (diagnostics["trace_case_id"],),
                ).fetchone()
            )
        info["diagnostics"] = diagnostics
    return evidence, info


@app.get("/api/options")
def options():
    with closing(db()) as connection:
        values = {
            key: [r[0] for r in connection.execute(sql)]
            for key, sql in {
                "municipalities": "select distinct municipality from cases order by 1",
                "types": "select distinct type from cases order by 1",
                "outcomes": "select distinct outcome from cases order by 1",
            }.items()
        }
        values["topics"] = GROUPS
        return values


@app.get("/api/cases")
def cases(
    q: str = "",
    municipality: str = "",
    role: str = "defendant",
    start: int = Query(2000, ge=1, le=9999),
    end: int = Query(2025, ge=1, le=9999),
    topic: str = "",
    topic_match: str = "all",
    type: str = "",
    outcome: str = "",
    page: int = Query(1, ge=1),
    sort: str = "relevance",
    export: bool = False,
    tier: int = Query(3, ge=1, le=3),
    mode: str = "keyword",
    limit: int = Query(350, ge=1, le=2000),
    rerank_limit: int = Query(80, ge=0, le=500),
    include_broad: bool = False,
    passages_per_case: int = Query(5, ge=1, le=12),
    rerank_batch_size: int = Query(16, ge=1, le=128),
    diagnostics: bool = False,
    trace_case: str = "",
    unique_cases: bool = False,
    population_covered: bool = False,
):
    if mode not in ("keyword", "semantic", "hybrid"):
        raise HTTPException(400, "Unknown search mode")
    if topic_match not in ("all", "any"):
        raise HTTPException(400, "Unknown topic match mode")
    selected_topics = list(dict.fromkeys(value for value in topic.split("|") if value))
    with closing(db()) as connection:
        connection.execute(
            "create temp table selected(case_id text primary key, score real, category text)"
        )
        evidence, info = run_search(
            connection,
            q,
            municipality,
            role,
            start,
            end,
            selected_topics,
            type,
            outcome,
            tier,
            mode,
            limit,
            rerank_limit,
            include_broad,
            passages_per_case,
            rerank_batch_size,
            {} if diagnostics or trace_case else None,
            trace_case,
            topic_match,
        )
        page_where = (
            " where results.id in (select min(id) from result_records group by case_id)"
            if unique_cases
            else ""
        )
        orders = {
            "newest": "year desc,date desc",
            "oldest": "year,date",
            "municipality": "municipality,date desc",
            "type": "type,date desc",
            "relevance": "case category when 'strong' then 0 when 'related' then 1 when 'broad' then 2 else 3 end,score desc,date desc",
        }
        order = orders.get(sort, orders["relevance"]) + ",id"
        count, unique = connection.execute(
            "select count(*),count(distinct case_id) from result_records"
        ).fetchone()
        if export:
            rows = connection.execute(
                """select results.*,
                (select enriched_outcome from v3.outcome_summary
                 where case_id=results.case_id) enriched_outcome
                from result_details results""" + page_where + " order by " + order,
            )
            output = io.StringIO()
            writer = csv.writer(output)
            writer.writerow(
                [
                    "case_id",
                    "case_number",
                    "title",
                    "municipality",
                    "municipal_role",
                    "file_date",
                    "court_case_type",
                    "provisional_outcome",
                    "enriched_outcome",
                    "search_mode",
                    "relevance_category",
                    "supporting_evidence",
                    "evidence_dates",
                    "topics",
                    "topic_tiers",
                    "source_url",
                ]
            )
            for row in rows:
                cid = row["case_id"]
                ev = evidence[cid][2] if cid in evidence else []
                topics = connection.execute(
                    "select topic,min(tier) tier from v3.topic_evidence where case_id=? group by topic",
                    (cid,),
                ).fetchall()
                fields = [
                    cid,
                    row["case_number"],
                    row["title"],
                    row["municipality"],
                    (
                        role
                        if role in ("defendant", "plaintiff")
                        else (
                            "defendant"
                            if row["defendant"]
                            else "plaintiff" if row["plaintiff"] else "other"
                        )
                    ),
                    row["date"],
                    row["type"],
                    row["outcome"],
                    row["enriched_outcome"] or "",
                    mode,
                    row["category"],
                    " | ".join(p["text"] for p in ev[:3]),
                    " | ".join(p["date"] or "" for p in ev[:3]),
                    " | ".join(t["topic"] for t in topics),
                    " | ".join(f"{t['topic']}:{t['tier']}" for t in topics),
                    "",
                ]
                writer.writerow(
                    [
                        (
                            "'" + v
                            if isinstance(v, str)
                            and v.startswith(("=", "+", "-", "@", "\t", "\r"))
                            else v
                        )
                        for v in fields
                    ]
                )
            return StreamingResponse(
                iter([output.getvalue()]),
                media_type="text/csv",
                headers={"Content-Disposition": "attachment; filename=cases_v3.csv"},
            )
        rows = []
        page_sql = """select results.*,
            (select enriched_outcome from v3.outcome_summary
            where case_id=results.case_id) enriched_outcome,
            (select uncertainty from v3.outcome_summary where case_id=results.case_id) outcome_uncertainty
            from result_details results"""
        for row in connection.execute(
            page_sql + page_where + " order by " + order + " limit 50 offset ?",
            (50 * (page - 1),),
        ):
            item = dict(row)
            item["relevance"] = item.pop("category")
            item.pop("score")
            item["passages"] = evidence.get(row["case_id"], (0, "", []))[2][:3]
            item["assessment"] = (
                evidence[row["case_id"]][3] if row["case_id"] in evidence else {}
            )
            rows.append(item)
        years = [
            list(row)
            for row in connection.execute(
                "select year,count(*) from result_records group by year order by year"
            )
        ]
        matching_towns = {
            row["municipality"]: dict(row)
            for row in connection.execute(
                """select municipality,count(*) count,count(distinct case_id) unique_cases
                   from result_records group by municipality order by count desc,municipality"""
            )
        }
        towns = [
            [row["municipality"], row["count"]]
            for row in list(matching_towns.values())[:12]
        ]
        map_rows = [
            matching_towns.get(
                r[0], {"municipality": r[0], "count": 0, "unique_cases": 0}
            )
            for r in connection.execute(
                "select distinct municipality from cases order by municipality"
            )
        ]
        populations = defaultdict(dict)
        for town, year, pop in connection.execute(
            "select municipality,year,population from population where year between ? and ?",
            (start, end),
        ):
            if pop:
                populations[town][year] = pop
        population_years = sorted(
            {year for town in populations.values() for year in town}
        )
        rate_years = population_years if population_covered else range(start, end + 1)
        rate_counts = defaultdict(int)
        if population_covered and population_years:
            placeholders = ",".join("?" for _ in population_years)
            rate_counts.update(
                connection.execute(
                    f"select municipality,count(*) from result_records where year in ({placeholders}) group by municipality",
                    population_years,
                )
            )
        for row in map_rows:
            row["dor_code"] = dor_codes().get(row["municipality"])
            available = [populations[row["municipality"]].get(y) for y in rate_years]
            row["rate_count"] = (
                rate_counts[row["municipality"]] if population_covered else row["count"]
            )
            row["rate"] = (
                round(100000 * row["rate_count"] / sum(available), 2)
                if available and all(available)
                else None
            )
            row["population_years"] = sum(v is not None for v in available)
        categories = dict(
            connection.execute(
                "select category,count(distinct case_id) from result_records group by category"
            ).fetchall()
        )
        topic_tiers = {"direct": 0, "related": 0, "broad": 0}
        if selected_topics:
            placeholders = ",".join("?" for _ in selected_topics)
            labels = {1: "direct", 2: "related", 3: "broad"}
            tier_aggregate = "max" if topic_match == "all" else "min"
            for best_tier, tier_count in connection.execute(
                f"""select case_tier,count(*) from (
                        select case_id,{tier_aggregate}(best_tier) case_tier from (
                            select case_id,topic,min(tier) best_tier from v3.topic_evidence
                            where topic in ({placeholders}) and tier<=?
                              and case_id in (select case_id from result_records)
                            group by case_id,topic
                        ) group by case_id
                    ) group by case_tier""",
                [*selected_topics, tier],
            ):
                topic_tiers[labels[best_tier]] = tier_count
        covered = connection.execute(
            "select count(distinct case_id) from result_records where case_id in (select case_id from coverage)"
        ).fetchone()[0]
        return {
            "total": count,
            "unique": unique,
            "covered": covered,
            "categories": categories,
            "topic_tiers": topic_tiers,
            "municipalities": len(matching_towns),
            "year_coverage": [years[0][0], years[-1][0]] if years else [],
            "rows": rows,
            "years": years,
            "towns": towns,
            "map": map_rows,
            "map_rate_years": list(rate_years),
            "map_rate_count": sum(row["rate_count"] for row in map_rows),
            "info": info,
        }


@app.get("/api/detail/{cid}")
def detail(
    cid: str,
    q: str = "",
    topic: str = "",
    mode: str = "keyword",
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
):
    with closing(db()) as connection:
        case = connection.execute(
            "select * from cases where case_id=? limit 1", (cid,)
        ).fetchone()
        if case is None:
            raise HTTPException(404, "Case not found")
        topics = [
            dict(r)
            for r in connection.execute(
                """select topic,tier,rowid,date,text,matched from (
            select t.topic,t.tier,t.rowid,p.date,p.normalized text,t.matched,
                   row_number() over (partition by t.topic order by t.tier,t.rowid) number
            from v3.topic_evidence t join v3.passage p on p.rowid=t.rowid where t.case_id=?
            ) where number=1 order by tier,topic""",
                (cid,),
            )
        ]
        outcomes = [
            dict(r)
            for r in connection.execute(
                """select o.kind,o.date,o.rowid,o.scope_uncertain,s.text
            from v3.outcome_evidence o join search s on s.rowid=o.rowid
            where o.case_id=? order by o.date desc limit 30""",
                (cid,),
            )
        ]
        municipalities = [
            r[0]
            for r in connection.execute(
                "select distinct municipality from cases where case_id=?", (cid,)
            )
        ]
        attributed = attribute_outcomes(outcomes, municipalities)
        total = connection.execute(
            "select count(*) from v3.passage where case_id=? and duplicate_of is null",
            (cid,),
        ).fetchone()[0]
        entries = [
            dict(r)
            for r in connection.execute(
                """select p.rowid,p.date,p.source,s.text,p.procedural from v3.passage p
            join search s on s.rowid=p.rowid
            where p.case_id=? and p.duplicate_of is null order by p.date,p.rowid limit ? offset ?""",
                (cid, limit, offset),
            )
        ]
        return {
            "case": dict(case),
            "topics": topics,
            "outcomes": outcomes,
            "municipal_outcomes": attributed,
            "entries": entries,
            "total_entries": total,
            "offset": offset,
        }


@app.get("/")
def home():
    return FileResponse(BASE / "index.html")


@app.get("/style.css")
def style():
    return FileResponse(BASE / "style.css")


@app.get("/app.js")
def script():
    return FileResponse(BASE / "app.js")


@app.get("/municipalities.geojson")
def geography():
    return FileResponse(BASE / "municipalities.geojson")


app.mount("/maps", StaticFiles(directory=BASE / "maps"), name="maps")
