from collections import Counter
from contextlib import closing
import csv
import io
import sqlite3
import unittest
from fastapi.testclient import TestClient

from app import app, db
from evidence import normalize, relevance, topic_matches


class EvidenceTests(unittest.TestCase):
    def test_generic_discrimination_is_not_racial(self):
        topics = [
            name
            for name, _, _ in topic_matches(
                "The plaintiff alleged employment discrimination and retaliation."
            )
        ]
        self.assertNotIn("Racial discrimination", topics)
        self.assertIn("Discrimination, unspecified basis", topics)

    def test_police_employment_is_not_force(self):
        passages = [
            {
                "text": "Police department employee alleged sex discrimination and failure to promote.",
                "source": "docket",
            }
        ]
        self.assertEqual(
            relevance("Police officers using excessive force during arrests", passages),
            "insufficient",
        )

    def test_duplicate_normalization(self):
        self.assertEqual(
            normalize("Complaint filed Complaint filed"), "Complaint filed"
        )

    def test_specific_requirements(self):
        passages = [{"text": "Workplace harassment was alleged.", "source": "docket"}]
        self.assertEqual(
            relevance("City employee sexually harassed by a supervisor", passages),
            "insufficient",
        )

    def test_permitting_related_without_building_permit_denial(self):
        passages = [
            {
                "text": "The town's special permit requirements under its zoning bylaws were upheld.",
                "source": "docket",
            }
        ]
        self.assertEqual(
            relevance("Town refusing to grant a building permit", passages), "related"
        )


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.addClassCleanup(cls.client.close)

    def test_keyword_filters_and_map_total(self):
        response = self.client.get(
            "/api/cases",
            params={
                "q": "public records",
                "municipality": "Boston",
                "start": 2015,
                "end": 2025,
                "role": "defendant",
                "mode": "keyword",
            },
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(sum(row["count"] for row in data["map"]), data["total"])
        self.assertEqual(len(data["map"]), 351)
        self.assertTrue(all(row["dor_code"] for row in data["map"]))
        self.assertTrue(any(row["count"] == 0 for row in data["map"]))
        self.assertTrue(all(row["municipality"] == "Boston" for row in data["rows"]))
        self.assertTrue(all(2015 <= row["year"] <= 2025 for row in data["rows"]))

    def test_case_number_and_export(self):
        response = self.client.get(
            "/api/cases", params={"q": "1584CV01807", "mode": "keyword"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(
            any(row["case_number"] == "1584CV01807" for row in response.json()["rows"])
        )
        export = self.client.get(
            "/api/cases",
            params={"q": "1584CV01807", "mode": "keyword", "export": "true"},
        )
        self.assertEqual(export.status_code, 200)
        self.assertIn("supporting_evidence", export.text)

    def test_detail_has_outcome_evidence_and_deduplication(self):
        with closing(sqlite3.connect("explorer.sqlite")) as connection:
            cid = connection.execute(
                "select case_id from cases where case_number='1584CV01807' limit 1"
            ).fetchone()[0]
        data = self.client.get("/api/detail/" + cid).json()
        self.assertTrue(
            any(row["kind"] == "summary judgment" for row in data["outcomes"])
        )
        self.assertEqual(
            len({(row["date"], normalize(row["text"])) for row in data["entries"]}),
            len(data["entries"]),
        )
        next_page = self.client.get("/api/detail/" + cid, params={"offset": 50}).json()
        self.assertEqual(next_page["offset"], 50)

    def test_empty_search_and_topics(self):
        response = self.client.get(
            "/api/cases",
            params={
                "q": "",
                "municipality": "Billerica",
                "topic": "Special education",
                "tier": 2,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["categories"].get("unassessed"), response.json()["unique"]
        )

    def test_discrimination_topics_can_match_either(self):
        params = {"topic": "Racial discrimination|Sex and gender discrimination"}
        all_topics = self.client.get("/api/cases", params=params).json()
        either_topic = self.client.get(
            "/api/cases", params={**params, "topic_match": "any"}
        ).json()
        self.assertEqual(all_topics["unique"], 0)
        single_ids = {
            row["case_id"]
            for topic in params["topic"].split("|")
            for row in self.client.get("/api/cases", params={"topic": topic}).json()[
                "rows"
            ]
        }
        self.assertTrue(single_ids)
        self.assertEqual({r["case_id"] for r in either_topic["rows"]}, single_ids)
        self.assertEqual(sum(either_topic["topic_tiers"].values()), len(single_ids))

    def test_combined_topics_and_roles_share_one_result_set(self):
        topics = ("Public records", "Government transparency")
        base = {
            "topic": "|".join((*topics, topics[0])),
            "tier": 3,
            "sort": "oldest",
            "diagnostics": True,
        }
        with closing(db()) as connection:
            for role in ("defendant", "plaintiff"):
                with self.subTest(role=role):
                    params = {**base, "role": role}
                    expected = list(
                        connection.execute(
                            f"""
                        select id,case_id,municipality,year from cases
                        where {role}=1 and year between 2000 and 2025
                          and case_id in (select case_id from v3.topic_evidence where topic=? and tier<=3)
                          and case_id in (select case_id from v3.topic_evidence where topic=? and tier<=3)
                        order by year,date,id
                    """,
                            topics,
                        )
                    )
                    data = self.client.get("/api/cases", params=params).json()
                    unique = {r["case_id"] for r in expected}
                    self.assertEqual(data["total"], len(expected))
                    self.assertEqual(data["unique"], len(unique))
                    self.assertLessEqual(data["covered"], data["unique"])
                    self.assertLessEqual(data["unique"], data["total"])
                    self.assertEqual(sum(data["topic_tiers"].values()), len(unique))
                    self.assertEqual(sum(data["categories"].values()), len(unique))
                    self.assertEqual(
                        data["info"]["diagnostics"]["returned_records"], len(expected)
                    )
                    self.assertEqual(
                        data["info"]["diagnostics"]["returned_cases"], len(unique)
                    )
                    self.assertEqual(
                        dict(data["years"]), Counter(r["year"] for r in expected)
                    )
                    self.assertEqual(
                        {
                            r["municipality"]: r["count"]
                            for r in data["map"]
                            if r["count"]
                        },
                        Counter(r["municipality"] for r in expected),
                    )
                    rows = data["rows"][:]
                    for offset in range(50, len(expected), 50):
                        rows.extend(
                            self.client.get(
                                "/api/cases",
                                params={
                                    **params,
                                    "page": offset // 50 + 1,
                                },
                            ).json()["rows"]
                        )
                    self.assertEqual(
                        [r["id"] for r in rows], [r["id"] for r in expected]
                    )
                    export = self.client.get(
                        "/api/cases", params={**params, "export": True}
                    )
                    exported = list(csv.DictReader(io.StringIO(export.text)))
                    self.assertEqual(
                        [(r["case_id"], r["municipality"]) for r in exported],
                        [(r["case_id"], r["municipality"]) for r in expected],
                    )
                    self.assertTrue(all(r["municipal_role"] == role for r in exported))
                    unique_export = self.client.get(
                        "/api/cases",
                        params={
                            **params,
                            "export": True,
                            "unique_cases": True,
                        },
                    )
                    self.assertEqual(
                        Counter(
                            r["case_id"]
                            for r in csv.DictReader(io.StringIO(unique_export.text))
                        ),
                        Counter(unique),
                    )

    def test_text_relevance_counts_respect_topic_and_role_filters(self):
        data = self.client.get(
            "/api/cases",
            params={
                "q": "public records",
                "topic": "Public records|Government transparency",
                "role": "defendant",
                "municipality": "Boston",
                "include_broad": True,
                "unique_cases": True,
            },
        ).json()
        self.assertGreater(data["unique"], 0)
        self.assertEqual(
            Counter(r["relevance"] for r in data["rows"]), data["categories"]
        )
        self.assertEqual(sum(data["topic_tiers"].values()), data["unique"])
        self.assertTrue(
            all(r["municipality"] == "Boston" and r["defendant"] for r in data["rows"])
        )

    def test_roles_outcomes_topics_and_pagination(self):
        base = {"q": "", "municipality": "Boston", "start": 2015, "end": 2024}
        plaintiff = self.client.get(
            "/api/cases", params={**base, "role": "plaintiff"}
        ).json()
        self.assertTrue(all(row["plaintiff"] for row in plaintiff["rows"]))
        outcome = self.client.get(
            "/api/cases", params={**base, "outcome": "summary judgment"}
        ).json()
        self.assertEqual(outcome["total"], 0)
        topics = self.client.get(
            "/api/cases",
            params={
                **base,
                "topic": "Public records|Government transparency",
                "tier": 2,
            },
        ).json()
        self.assertGreater(topics["total"], 0)
        self.assertEqual(sum(topics["topic_tiers"].values()), topics["unique"])
        second = self.client.get("/api/cases", params={**base, "page": 2}).json()
        self.assertTrue(second["rows"])
        self.assertNotEqual(
            plaintiff["rows"][0]["case_id"], second["rows"][0]["case_id"]
        )
        boston = next(row for row in second["map"] if row["municipality"] == "Boston")
        self.assertEqual(boston["population_years"], 10)
        self.assertIsNotNone(boston["rate"])


if __name__ == "__main__":
    unittest.main()
