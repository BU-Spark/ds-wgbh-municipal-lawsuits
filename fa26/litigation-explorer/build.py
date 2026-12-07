from contextlib import closing
import csv
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "..")
DB = Path(__file__).with_name("explorer.sqlite")
TOPICS = {
    "Racial discrimination": r"racial discriminat|race discriminat|discriminat\w* based on race|racial profiling|race-based discriminat|discriminat\w* on the basis of race",
    "Civil rights": r"civil rights|1983\b|constitutional rights",
    "Police misconduct": r"excessive force|false arrest|wrongful arrest|police misconduct|unlawful search",
    "Employment": r"wrongful termination|employment discriminat|workplace harassment|retaliation",
    "Land and development": r"zoning|building permit|eminent domain|land use",
    "Personal injury": r"personal injury|negligence|premises liability",
    "Education": r"special education|school discriminat|individualized education",
    "Housing": r"housing discriminat|eviction|fair housing",
    "Government accountability": r"public records|open meeting law",
    "Disability discrimination": r"disability discriminat|americans with disabilities|reasonable accommodation",
}
patterns = {k: re.compile(v, re.I) for k, v in TOPICS.items()}


RACE = [
    r"racial discriminat|race discriminat|discriminat\w* (?:based on|on the basis of|on account of) race|race-based discriminat",
    r"racial (?:profiling|harassment|bias|animus|hostility)|racially motivated|racist|race and national origin|because of (?:his |her |their )?race",
    r"chapter 151b|ch\.?\s*151b|title vii|equal protection|disparate treatment|discriminat|civil rights",
]


def race_match(text):
    for tier, pattern in enumerate(RACE, 1):
        m = re.search(pattern, text, re.I)
        if m:
            return tier, m
    return None, None


def rows(p):
    with p.open(newline="", encoding="utf-8-sig") as f:
        yield from csv.DictReader(f)


FINAL = DB
DB = DB.with_suffix(".building")
DB.unlink(missing_ok=True)
with closing(sqlite3.connect(DB)) as c:
    c.executescript("""
        CREATE TABLE cases (
            id INTEGER PRIMARY KEY, case_id TEXT, municipality TEXT,
            case_number TEXT, title TEXT, type TEXT, year INTEGER, date TEXT,
            defendant INTEGER, plaintiff INTEGER, outcome TEXT, evidence TEXT
        );
        CREATE INDEX case_key ON cases(case_id);
        CREATE INDEX filters ON cases(municipality, year, defendant);
        CREATE VIRTUAL TABLE search USING fts5(
            case_id UNINDEXED, source UNINDEXED, date UNINDEXED, text
        );
        CREATE TABLE topics (
            case_id TEXT, topic TEXT, evidence TEXT, date TEXT, tier INTEGER,
            matched TEXT, PRIMARY KEY(case_id, topic)
        );
        CREATE INDEX topic_lookup ON topics(topic, tier, case_id);
        CREATE TABLE coverage(case_id TEXT PRIMARY KEY);
        CREATE TABLE population(municipality TEXT, year INTEGER, population REAL);
        """)

    def add(cid, source, date, text):
        if not text.strip():
            return
        c.execute("INSERT INTO search VALUES (?,?,?,?)", (cid, source, date, text))
        for k, p in patterns.items():
            tier, m = (
                race_match(text)
                if k == "Racial discrimination"
                else (1, p.search(text))
            )
            if m:
                key = (cid, k)
                if tier < tagged.get(key, 99):
                    tagged[key] = tier
                    c.execute(
                        "INSERT OR REPLACE INTO topics VALUES (?,?,?,?,?,?)",
                        (
                            cid,
                            k,
                            text[max(0, m.start() - 180) : m.end() + 240],
                            date,
                            tier,
                            m.group(),
                        ),
                    )

    seen = set()
    tagged = {}
    for r in rows(ROOT / "data/analysis/v3/municipal_cases_v3.csv"):
        cid = r["case_id"]
        c.execute(
            "INSERT INTO cases VALUES(NULL,?,?,?,?,?,?,?,?,?,?,?)",
            (
                cid,
                r["municipality"],
                r["case_number"],
                r["case_title"],
                r["case_type"],
                int(float(r["filing_year"])) if r["filing_year"] else None,
                r["file_date"],
                int(r["has_defendant"] == "1"),
                int(r["has_plaintiff"] == "1"),
                r["v3_disposition_type"],
                r["v3_evidence_text"],
            ),
        )
        if cid not in seen:
            add(
                cid,
                "case metadata",
                r["file_date"],
                " ".join(r[k] for k in ["case_number", "case_title", "case_type"]),
            )
            seen.add(cid)
    for r in rows(ROOT / "data/analysis/municipal_defendant_actions.csv"):
        if r["case_id"] in seen:
            text = r["action"] + " " + r["docket_text"]
            if text.strip():
                c.execute("INSERT OR IGNORE INTO coverage VALUES (?)", (r["case_id"],))
                add(r["case_id"], "docket", r["docket_date"], text)
    for r in rows(ROOT / "data/analysis/v3/municipal_litigation_finances_v3.csv"):
        if r["population"]:
            c.execute(
                "INSERT INTO population VALUES(?,?,?)",
                (r["municipality"], int(r["year"]), float(r["population"])),
            )
    c.commit()
    print("Cases:", c.execute("select count(*) from cases").fetchone()[0])
    print(c.execute("select topic,count(*) from topics group by topic").fetchall())
DB.replace(FINAL)
