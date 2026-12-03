"""Build reproducible website-only indexes without changing explorer.sqlite or semantic.npz."""

from contextlib import closing
from pathlib import Path
import re
import sqlite3
from evidence import normalize, topic_matches, PROCEDURAL, OUTCOME_RULES

BASE = Path(__file__).parent
SOURCE = BASE / "explorer.sqlite"
TARGET = BASE / "explorer_v3.sqlite"


def build():
    from theme_maps import build as theme_maps
    from generate_geography import build as geography

    if not all(
        (BASE / "maps" / name).exists()
        for name in (
            "municipal_defendant_counts.html",
            "municipal_defendant_rates.html",
        )
    ):
        theme_maps()
    if not (BASE / "municipalities.geojson").exists():
        geography()
    with closing(sqlite3.connect(f"file:{SOURCE}?mode=ro", uri=True)) as source:
        with closing(sqlite3.connect(TARGET)) as target:
            index(source, target)


def index(source, target):
    target.executescript("""
    CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT);
    CREATE TABLE IF NOT EXISTS passage(rowid INTEGER PRIMARY KEY,case_id TEXT,date TEXT,source TEXT,normalized TEXT,procedural INTEGER,duplicate_of INTEGER);
    CREATE INDEX IF NOT EXISTS passage_case ON passage(case_id,rowid);
    CREATE TABLE IF NOT EXISTS topic_evidence(case_id TEXT,topic TEXT,tier INTEGER,rowid INTEGER,matched TEXT,PRIMARY KEY(case_id,topic,rowid));
    CREATE INDEX IF NOT EXISTS topic_filter ON topic_evidence(topic,tier,case_id);
    CREATE TABLE IF NOT EXISTS outcome_evidence(case_id TEXT,kind TEXT,rowid INTEGER,date TEXT,scope_uncertain INTEGER,PRIMARY KEY(case_id,kind,rowid));
    CREATE INDEX IF NOT EXISTS outcome_case ON outcome_evidence(case_id);
    """)
    source_count = source.execute("select count(*) from search").fetchone()[0]
    source_stamp = SOURCE.stat().st_mtime_ns
    if (
        target.execute("select value from meta where key='source_count'").fetchone()
        == (str(source_count),)
        and target.execute("select value from meta where key='version'").fetchone()
        == ("4",)
        and target.execute("select value from meta where key='source_stamp'").fetchone()
        == (str(source_stamp),)
    ):
        target.execute(
            "update topic_evidence set tier=3 where tier<3 and rowid in (select rowid from passage where procedural=1)"
        )
        target.commit()
        from enrich_outcomes import build as enrich

        enrich(target)
        print("V3 index already current")
        return
    target.executescript(
        "DELETE FROM passage; DELETE FROM topic_evidence; DELETE FROM outcome_evidence; DELETE FROM meta;"
    )
    seen = {}
    for rid, cid, date, src, text in source.execute(
        "select rowid,case_id,date,source,text from search"
    ):
        norm = normalize(text)
        key = (cid, date, norm.casefold())
        duplicate = seen.setdefault(key, rid)
        duplicate_of = duplicate if duplicate != rid else None
        target.execute(
            "insert into passage values(?,?,?,?,?,?,?)",
            (
                rid,
                cid,
                date,
                src,
                norm,
                int(bool(PROCEDURAL.search(norm))),
                duplicate_of,
            ),
        )
        if duplicate_of is None:
            for topic, tier, matched in topic_matches(norm, src):
                target.execute(
                    "insert or ignore into topic_evidence values(?,?,?,?,?)",
                    (cid, topic, tier, rid, matched),
                )
            for kind, pattern in OUTCOME_RULES.items():
                if src != "case metadata" and pattern.search(norm):
                    uncertain = int(
                        bool(
                            re.search(
                                r"partial|as to|against (?:one|the) defendant|union.s original complaint",
                                norm,
                                re.I,
                            )
                        )
                    )
                    target.execute(
                        "insert or ignore into outcome_evidence values(?,?,?,?,?)",
                        (cid, kind, rid, date, uncertain),
                    )
        if rid % 20000 == 0:
            target.commit()
            print(f"indexed {rid}/{source_count}", flush=True)
    target.execute("insert into meta values('source_count',?)", (str(source_count),))
    target.execute("insert into meta values('version','4')")
    target.execute("insert into meta values('source_stamp',?)", (str(source_stamp),))
    target.execute(
        "update topic_evidence set tier=3 where tier<3 and rowid in (select rowid from passage where procedural=1)"
    )
    target.commit()
    from enrich_outcomes import build as enrich

    enrich(target)
    print("V3 index ready:", TARGET)


if __name__ == "__main__":
    build()
