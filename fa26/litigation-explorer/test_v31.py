from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import math
import sqlite3
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import app, db
from evaluate import metrics
from evidence import assess, interpret
from retrieval import diverse_hits, rank_cases


def passage(text, rowid=1, cid="a", date="2025-01-01"):
    return {
        "text": text,
        "date": date,
        "rowid": rowid,
        "case_id": cid,
        "procedural": 0,
        "duplicate_of": None,
        "source": "docket",
    }


class MetricTests(unittest.TestCase):
    def test_shared_ideal_includes_omitted_result(self):
        judged = {"best": 3, "other": 2, "wrong": 0}
        result = metrics({1: "wrong", 3: "other"}, judged)
        expected = (3 / math.log2(4)) / (7 + 3 / math.log2(3))
        self.assertAlmostEqual(result["ndcg@5"], expected)
        self.assertEqual(result["precision@5"], 1 / 5)
        self.assertEqual(result["returned_precision@5"], 1 / 2)
        self.assertEqual(result["mrr"], 1 / 3)
        self.assertEqual(result["relevant_judged"], 1)

    def test_unjudged_not_counted_as_nonrelevant(self):
        result = metrics({1: "unjudged", 2: "known"}, {"known": 2})
        self.assertEqual((result["judged"], result["returned"]), (1, 2))
        self.assertNotIn("precision@5", result)

    def test_empty_retrieval_against_judged_pool(self):
        self.assertEqual(metrics({}, {"known": 3})["ndcg@20"], 0)


class RetrievalTests(unittest.TestCase):
    def test_case_budgets_and_duplicate_passages(self):
        large_case = [(i, 1, "long") for i in range(1, 100)]
        self.assertEqual(
            diverse_hits([*large_case, (100, 0.5, "short"), (101, 0.3, "other")], 2, 2),
            [(1, 1, "long"), (2, 1, "long"), (100, 0.5, "short")],
        )
        data = {
            1: passage("same passage"),
            2: passage("same   passage", 2, date="2025-02-01"),
            3: passage("other evidence", 3, "b"),
        }
        diagnostics = {"timings_ms": {}}
        result, _ = rank_cases(
            "free form",
            interpret("free form"),
            {"keyword": [(1, 1, "a")], "semantic": [(2, 1, "a"), (3, 0.5, "b")]},
            data,
            5,
            0,
            16,
            diagnostics,
        )
        self.assertEqual(diagnostics["deduplicated_passages"], 2)
        self.assertEqual(set(result), {"a", "b"})
        self.assertEqual(len(result["a"][2]), 1)

    def test_union_and_reranker_success_and_fallback(self):
        sources = {"keyword": [(1, 1, "a")], "semantic": [(2, 1, "b"), (3, 0.8, "b")]}
        data = {
            1: passage("lexical"),
            2: passage("semantic", 2, "b"),
            3: passage("similar", 3, "b"),
        }
        args = ("free form", interpret("free form"), sources, data, 5, 2, 16)
        with patch("retrieval.rerank_model.run", return_value=[0, 1]) as predict:
            diagnostics = {"timings_ms": {}}
            result, info = rank_cases(*args, diagnostics)
            self.assertTrue(info["reranking_active"])
            self.assertEqual(len(predict.call_args.args[1]), 2)
            self.assertEqual(diagnostics["rerank_selected_cases"], 2)
            self.assertEqual(set(result), {"a", "b"})
        with patch(
            "retrieval.rerank_model.run", side_effect=RuntimeError("missing model")
        ):
            _, info = rank_cases(*args, None)
            self.assertEqual(info["reranking_status"], "fallback")
            self.assertFalse(info["reranking_active"])


class DocketTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.addClassCleanup(cls.client.close)

    def docket(self, number):
        with closing(db()) as connection:
            return [
                dict(row)
                for row in connection.execute(
                    """select distinct p.rowid,p.date,p.source,p.procedural,s.text
                   from cases c join v3.passage p on p.case_id=c.case_id
                   join search s on s.rowid=p.rowid
                   where c.case_number=? and p.duplicate_of is null""",
                    (number,),
                )
            ]

    def assessment(self, number, query):
        entries = self.docket(number)
        self.assertTrue(entries, number)
        return assess(interpret(query), entries), entries

    def test_race_concepts_correspond_to_docket(self):
        query = "Municipal employees fired because of their race"
        for number in ("2183CV00900", "1084CV02213"):
            result, _ = self.assessment(number, query)
            self.assertEqual(result["category"], "broad", number)
            self.assertIn("Racial discrimination", result["supported"])
            self.assertIn("Wrongful termination", result["unsupported"])
        result, _ = self.assessment("1881CV02411", query)
        self.assertNotIn("Racial discrimination", result["supported"])

    def test_excessive_force_allegations(self):
        query = "Police officers using excessive force during arrests"
        for number in ("1883CV01376", "2583CV00710"):
            result, entries = self.assessment(number, query)
            self.assertEqual(result["category"], "strong", number)
            self.assertTrue(
                any(
                    "Excessive force" in p["supported_concepts"]
                    and p["evidence_kind"] in ("Direct allegation", "Party assertion")
                    for p in entries
                )
            )
        self.assertEqual(
            self.assessment("0784CV03687", query)[0]["category"], "insufficient"
        )

    def test_education_and_harassment_context(self):
        education = "Students denied special education services"
        result, entries = self.assessment("0885CV02104", education)
        self.assertEqual(result["category"], "strong")
        self.assertTrue(
            any("REMANDED" in p["text"] and p["supported_concepts"] for p in entries)
        )
        self.assertEqual(
            self.assessment("1081CV04657", education)[0]["category"], "broad"
        )
        harassment = "City employee sexually harassed by a supervisor"
        result, entries = self.assessment("2181CV01004", harassment)
        self.assertNotEqual(result["category"], "strong")
        self.assertTrue(
            any(
                p["evidence_kind"] == "Reference to another case or incident"
                for p in entries
            )
        )
        self.assertEqual(
            self.assessment("1979CV00638", harassment)[0]["category"], "insufficient"
        )

    def test_supervisor_must_be_the_alleged_actor(self):
        query = "City employee sexually harassed by a supervisor"
        intent = interpret(query)
        result = assess(
            intent,
            [
                passage(
                    "The city employee alleges sexual harassment by a coworker and reported it to her supervisor."
                )
            ],
        )
        self.assertEqual(result["category"], "related")
        self.assertIn("Supervisor named as alleged actor", result["unsupported"])
        direct = assess(
            intent,
            [
                passage(
                    "The city employee alleges she was sexually harassed by her supervisor."
                )
            ],
        )
        self.assertEqual(direct["category"], "strong")
        self.assertEqual(self.assessment("2181CV02271", query)[0]["category"], "broad")

    def test_permitting_and_records(self):
        for number in ("1284CV01883", "1785CV01332", "14 MISC 486950"):
            result, _ = self.assessment(
                number, "Town refusing to grant a building permit"
            )
            self.assertIn("Building permits", result["supported"])
        for number in ("2181CV00792", "2585CV01319", "1277CV01837", "1584CV01807"):
            result, _ = self.assessment(
                number, "Municipality failed to disclose public records"
            )
            self.assertIn("Public records", result["supported"])

    def test_unknown_and_unrelated_mentions(self):
        intent = interpret("unusual compound hypothetical")
        self.assertEqual(
            assess(intent, [passage("Generic dispute")])["category"], "unassessed"
        )
        intent = interpret("police excessive force during arrest")
        result = assess(
            intent,
            [
                passage(
                    "Motion to exclude evidence of excessive force in unrelated cases."
                )
            ],
        )
        self.assertEqual(result["category"], "broad")
        self.assertFalse(result["supported"])

    def test_unrelated_entries_do_not_establish_combined_allegation(self):
        intent = interpret("Municipal employees fired because of their race")
        result = assess(
            intent,
            [
                passage("Plaintiff alleges race discrimination by the city."),
                passage(
                    "City states a third party was fired from their job.",
                    2,
                    date="2025-01-20",
                ),
            ],
        )
        self.assertFalse(result["linked_essential"])
        self.assertNotEqual(result["category"], "strong")

    def test_concurrent_requests_apply_independent_filters(self):
        def search(town):
            return self.client.get(
                "/api/cases",
                params={
                    "q": "public records",
                    "municipality": town,
                    "include_broad": True,
                },
            ).json()

        towns = ("Boston", "Brookfield")
        with ThreadPoolExecutor(2) as executor:
            for town, data in zip(towns, executor.map(search, towns)):
                self.assertTrue(data["rows"])
                self.assertEqual({row["municipality"] for row in data["rows"]}, {town})
                self.assertEqual(
                    sum(row["count"] for row in data["map"]), data["total"]
                )

    def test_filters_before_semantic_and_case_number(self):
        checked = []

        def retrieve(q, eligible, *args, **kwargs):
            checked.extend(eligible.values())
            return []

        with patch("semantic.retrieve_filtered", side_effect=retrieve):
            response = self.client.get(
                "/api/cases",
                params={
                    "q": "public records",
                    "mode": "semantic",
                    "municipality": "Boston",
                    "start": 2020,
                    "end": 2020,
                    "outcome": "unknown",
                    "diagnostics": True,
                },
            )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(checked)
        with closing(db()) as connection:
            expected = {
                row[0]
                for row in connection.execute(
                    """select case_id from cases where municipality='Boston' and year=2020
                   and outcome='unknown' and defendant=1"""
                )
            }
        self.assertLessEqual(set(checked), expected)
        excluded = self.client.get(
            "/api/cases", params={"q": "1084cv02213", "municipality": "Dracut"}
        )
        self.assertEqual(excluded.json()["total"], 0)

    def test_population_coverage_and_closed_connections(self):
        connections = []

        connect = sqlite3.connect

        def track(*args, **kwargs):
            connection = connect(*args, **kwargs, check_same_thread=False)
            connections.append(connection)
            return connection

        with patch("app.sqlite3.connect", side_effect=track):
            plain = self.client.get(
                "/api/cases", params={"start": 2024, "end": 2025}
            ).json()
            clipped = self.client.get(
                "/api/cases",
                params={
                    "start": 2024,
                    "end": 2025,
                    "population_covered": True,
                },
            ).json()
        self.assertEqual(plain["total"], clipped["total"])
        self.assertEqual(clipped["map_rate_years"], [2024])
        self.assertEqual(clipped["map_rate_count"], dict(clipped["years"])[2024])
        self.assertTrue(any(row["rate"] is not None for row in clipped["map"]))
        self.assertTrue(all(row["rate"] is None for row in plain["map"]))
        for connection in connections:
            with self.assertRaisesRegex(sqlite3.ProgrammingError, "closed database"):
                connection.execute("select 1")

    def test_municipal_outcome_needs_named_party(self):
        for number, expected in (
            ("1979CV00638", {"Springfield"}),
            ("1881CV02411", set()),
            ("0683CV01194", set()),
            ("1584CV01807", set()),
        ):
            with closing(db()) as connection:
                cid = connection.execute(
                    "select case_id from cases where case_number=?", (number,)
                ).fetchone()[0]
            data = self.client.get(f"/api/detail/{cid}").json()
            self.assertTrue(data["outcomes"])
            self.assertEqual(set(data["municipal_outcomes"]), expected)


if __name__ == "__main__":
    unittest.main()
