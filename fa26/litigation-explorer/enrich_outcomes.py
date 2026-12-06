"""Summarize detected docket dispositions in a website-only derived table."""

from collections import defaultdict
from contextlib import closing
import re
from pathlib import Path
import sqlite3

BASE = Path(__file__).parent
EXCLUDE = {"appeal", "satisfaction of judgment"}


def build(connection=None):
    if connection is None:
        with closing(sqlite3.connect(BASE / "explorer_v3.sqlite")) as owned:
            build(owned)
        return
    connection.executescript("""
        create table if not exists outcome_summary(
            case_id text primary key, enriched_outcome text,
            evidence_rowids text, uncertainty text);
        delete from outcome_summary;
    """)
    grouped = defaultdict(list)
    for cid, kind, rid, date, uncertain in connection.execute(
        "select case_id,kind,rowid,date,scope_uncertain from outcome_evidence order by date,rowid"
    ):
        grouped[cid].append((kind, rid, date, uncertain))
    for cid, records in grouped.items():
        dispositions = [record for record in records if record[0] not in EXCLUDE]
        chosen = dispositions[-1] if dispositions else records[-1]
        kinds = {record[0] for record in dispositions}
        uncertainty = []
        if chosen[3]:
            uncertainty.append("scope may be limited to some claims or parties")
        if len(kinds) > 1:
            uncertainty.append("multiple disposition signals; inspect chronology")
        if chosen[0] in EXCLUDE:
            uncertainty.append(
                "procedural signal only; final disposition not established"
            )
        connection.execute(
            "insert into outcome_summary values(?,?,?,?)",
            (
                cid,
                chosen[0],
                "|".join(str(record[1]) for record in dispositions[-5:]),
                "; ".join(uncertainty),
            ),
        )
    connection.commit()


if __name__ == "__main__":
    build()


def attribute_outcomes(outcomes, municipalities):
    attributed = {}
    for item in outcomes:
        text = item["text"]
        for municipality in municipalities:
            name = rf"(?:City|Town) of {re.escape(municipality)}(?![\w-])"
            dismissal = (
                item["kind"] == "judgment following motion to dismiss"
                and re.search(r"\bjudgment\b", text, re.I)
                and re.search(rf"{name}.{{0,65}}motion to dismiss", text, re.I)
                and re.search(
                    r"motion to dismiss.{0,40}(?:allowed|granted)", text, re.I
                )
            )
            if dismissal and not item["scope_uncertain"]:
                attributed.setdefault(
                    municipality,
                    {
                        "disposition": "Named municipality's motion to dismiss allowed",
                        "rowid": item["rowid"],
                        "date": item["date"],
                        "text": text,
                    },
                )
        if re.search(r"union.{0,90}original complaint", text, re.I):
            item["party_attribution"] = "Union's original complaint"
        elif re.search(r"judgment enters for all defendants", text, re.I):
            item["party_attribution"] = "All defendants as described in the entry"
        else:
            item["party_attribution"] = next(
                (
                    town
                    for town, record in attributed.items()
                    if record["rowid"] == item["rowid"]
                ),
                None,
            )
    return attributed
