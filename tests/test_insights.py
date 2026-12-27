from __future__ import annotations

import http.client
import json
import threading
import unittest

from src.merit.api import create_server
from src.merit.insights import build_insights, find_shortest_path
from src.merit.store import GraphStore, NotFoundError, ValidationError


class GraphInsightsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = GraphStore(":memory:")

    def tearDown(self) -> None:
        self.store.close()

    def entity(self, name: str, kind: str = "condition") -> dict:
        return self.store.create_entity({"name": name, "kind": kind})

    def edge(self, source: dict, target: dict, relation_type: str = "related_to") -> dict:
        return self.store.create_relationship({
            "source_id": source["id"],
            "target_id": target["id"],
            "relation_type": relation_type,
        })

    def test_insights_report_components_degrees_and_evidence(self) -> None:
        alpha = self.entity("Alpha")
        beta = self.entity("Beta", "symptom")
        gamma = self.entity("Gamma", "test")
        self.entity("Isolated")
        first = self.edge(alpha, beta, "associated_with")
        self.edge(beta, gamma, "tests_for")
        evidence = self.store.create_evidence(first["id"], {
            "title": "Illustrative evidence item",
            "evidence_type": "systematic_review",
            "doi": "10.1000/merit-insights-test",
            "published_year": 2025,
        })
        self.store.review_evidence(evidence["id"], {
            "decision": "accepted_for_research",
            "reviewer": "Test reviewer",
            "notes": "Research intake only.",
        })
        report = build_insights(self.store.export_data())
        self.assertEqual(report["graph"]["entity_count"], 4)
        self.assertEqual(report["graph"]["connected_component_count"], 2)
        self.assertEqual(report["graph"]["component_sizes"], [3, 1])
        self.assertEqual(report["graph"]["isolated_entity_count"], 1)
        self.assertEqual(report["graph"]["top_connected_concepts"][0]["id"], beta["id"])
        self.assertEqual(report["evidence"]["record_count"], 1)
        self.assertEqual(report["evidence"]["relationships_with_evidence"], 1)
        self.assertEqual(report["evidence"]["relationships_without_evidence"], 1)
        self.assertEqual(report["evidence"]["relationship_coverage_percent"], 50.0)
        self.assertEqual(report["evidence"]["review_status_counts"], {"accepted_for_research": 1})
        self.assertEqual(report["evidence"]["publication_year_counts"], {"2025": 1})

    def test_path_finds_shortest_route_and_preserves_orientation(self) -> None:
        alpha = self.entity("Alpha")
        beta = self.entity("Beta", "symptom")
        gamma = self.entity("Gamma", "test")
        first = self.edge(alpha, beta, "associated_with")
        second = self.edge(beta, gamma, "tests_for")
        result = find_shortest_path(self.store.export_data(), alpha["id"], gamma["id"])
        self.assertTrue(result["path_found"])
        self.assertEqual(result["distance"], 2)
        self.assertEqual([row["id"] for row in result["entities"]], [
            alpha["id"], beta["id"], gamma["id"],
        ])
        self.assertEqual([row["id"] for row in result["relationships"]], [first["id"], second["id"]])
        self.assertEqual(
            [row["traversal_direction"] for row in result["relationships"]],
            ["forward", "forward"],
        )

    def test_path_direction_depth_and_validation(self) -> None:
        alpha = self.entity("Alpha")
        beta = self.entity("Beta")
        gamma = self.entity("Gamma")
        isolated = self.entity("Isolated")
        self.edge(alpha, beta)
        self.edge(beta, gamma)
        reverse = find_shortest_path(self.store.export_data(), beta["id"], alpha["id"])
        self.assertTrue(reverse["path_found"])
        self.assertEqual(reverse["relationships"][0]["traversal_direction"], "reverse")
        self.assertFalse(find_shortest_path(
            self.store.export_data(), beta["id"], alpha["id"], direction="outgoing",
        )["path_found"])
        self.assertTrue(find_shortest_path(
            self.store.export_data(), beta["id"], alpha["id"], direction="incoming",
        )["path_found"])
        self.assertFalse(find_shortest_path(
            self.store.export_data(), alpha["id"], gamma["id"], max_depth=1,
        )["path_found"])
        self.assertFalse(find_shortest_path(
            self.store.export_data(), alpha["id"], isolated["id"],
        )["path_found"])
        with self.assertRaises(ValidationError):
            find_shortest_path(self.store.export_data(), alpha["id"], gamma["id"], max_depth=9)
        with self.assertRaises(ValidationError):
            find_shortest_path(self.store.export_data(), alpha["id"], gamma["id"], direction="sideways")
        with self.assertRaises(NotFoundError):
            find_shortest_path(self.store.export_data(), "missing", gamma["id"])

    def test_insights_reject_malformed_and_oversized_snapshots(self) -> None:
        with self.assertRaises(ValidationError):
            build_insights({"entities": [], "relationships": None})
        oversized = {"entities": [{"id": str(i)} for i in range(10_001)], "relationships": []}
        with self.assertRaises(ValidationError):
            build_insights(oversized)


class InsightsApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = GraphStore(":memory:")
        self.server = create_server("127.0.0.1", 0, self.store, api_key="k" * 40)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.port = self.server.server_address[1]

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.store.close()

    def request(self, path: str) -> tuple[int, dict]:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        connection.request("GET", path, headers={"Authorization": "Bearer " + "k" * 40})
        response = connection.getresponse()
        body = response.read()
        connection.close()
        return response.status, json.loads(body.decode("utf-8"))

    def test_insights_and_path_routes(self) -> None:
        alpha = self.store.create_entity({"name": "API alpha", "kind": "condition"})
        beta = self.store.create_entity({"name": "API beta", "kind": "symptom"})
        edge = self.store.create_relationship({
            "source_id": alpha["id"],
            "target_id": beta["id"],
            "relation_type": "associated_with",
        })
        status, path = self.request(
            f"/api/v1/paths?source_id={alpha['id']}&target_id={beta['id']}"
        )
        self.assertEqual(status, 200)
        self.assertTrue(path["path_found"])
        self.assertEqual(path["relationships"][0]["id"], edge["id"])
        status, report = self.request("/api/v1/insights")
        self.assertEqual(status, 200)
        self.assertEqual(report["graph"]["entity_count"], 2)
        self.assertEqual(report["graph"]["relationship_count"], 1)

    def test_path_route_validates_required_fields_and_direction(self) -> None:
        status, missing = self.request("/api/v1/paths")
        self.assertEqual(status, 422)
        self.assertIn("source_id", missing["error"])
        alpha = self.store.create_entity({"name": "API alpha", "kind": "condition"})
        beta = self.store.create_entity({"name": "API beta", "kind": "symptom"})
        status, invalid = self.request(
            f"/api/v1/paths?source_id={alpha['id']}&target_id={beta['id']}&direction=sideways"
        )
        self.assertEqual(status, 422)
        self.assertIn("direction", invalid["error"])


if __name__ == "__main__":
    unittest.main()
