from __future__ import annotations

import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path

from src.merit.api import create_server
from src.merit.store import GraphStore


class ApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.store = GraphStore(Path(self.temp_dir.name) / "api.db")
        self.server = create_server("127.0.0.1", 0, self.store, api_key="x" * 40, max_body_bytes=1024)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.port = self.server.server_address[1]

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.store.close()
        self.temp_dir.cleanup()

    def request(self, method: str, path: str, payload: dict | None = None, *, auth: bool = True):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {"Content-Type": "application/json"}
        if auth:
            headers["Authorization"] = "Bearer " + "x" * 40
        connection.request(method, path, body=body, headers=headers)
        response = connection.getresponse()
        data = response.read()
        connection.close()
        return response.status, json.loads(data.decode("utf-8"))

    def test_health_is_public_and_reports_database_readiness(self) -> None:
        status, health = self.request("GET", "/health", auth=False)
        self.assertEqual(status, 200)
        self.assertEqual(health["status"], "ok")
        self.assertEqual(health["database"]["schema_version"], 2)
        status, error = self.request("GET", "/api/v1/entities", auth=False)
        self.assertEqual(status, 401)
        self.assertIn("Authentication", error["error"])

    def test_entity_relationship_and_graph_api(self) -> None:
        status, result = self.request("POST", "/api/v1/entities", {"name": "Example infection", "kind": "condition"})
        self.assertEqual(status, 201)
        first_id = result["item"]["id"]
        status, result = self.request("POST", "/api/v1/entities", {"name": "Example fever", "kind": "symptom"})
        self.assertEqual(status, 201)
        second_id = result["item"]["id"]
        status, relation = self.request("POST", "/api/v1/relationships", {
            "source_id": second_id, "target_id": first_id, "relation_type": "symptom_of",
        })
        self.assertEqual(status, 201)
        self.assertEqual(relation["item"]["relation_type"], "symptom_of")
        relationship_id = relation["item"]["id"]
        status, entity = self.request("GET", f"/api/v1/entities/{first_id}")
        self.assertEqual(status, 200)
        self.assertEqual(entity["item"]["name"], "Example infection")
        status, relationships = self.request("GET", f"/api/v1/relationships?entity_id={first_id}")
        self.assertEqual(status, 200)
        self.assertEqual(len(relationships["items"]), 1)
        status, graph = self.request("GET", f"/api/v1/graph?entity_id={first_id}&depth=1")
        self.assertEqual(status, 200)
        self.assertEqual(len(graph["entities"]), 2)
        status, deleted_relation = self.request("DELETE", f"/api/v1/relationships/{relationship_id}")
        self.assertEqual(status, 200)
        self.assertTrue(deleted_relation["deleted"])
        status, listed = self.request("GET", "/api/v1/entities?kind=condition")
        self.assertEqual(status, 200)
        self.assertEqual(len(listed["items"]), 1)


    def test_relationship_endpoint_supports_pagination(self) -> None:
        status, created = self.request(
            "POST", "/api/v1/entities", {"name": "Relationship root", "kind": "condition"}
        )
        self.assertEqual(status, 201)
        root_id = created["item"]["id"]
        targets = []
        for index in range(3):
            status, created = self.request(
                "POST", "/api/v1/entities", {"name": f"Relationship target {index}", "kind": "symptom"}
            )
            self.assertEqual(status, 201)
            targets.append(created["item"]["id"])
        for target_id in targets:
            status, _ = self.request("POST", "/api/v1/relationships", {
                "source_id": root_id,
                "target_id": target_id,
                "relation_type": "related_to",
            })
            self.assertEqual(status, 201)

        status, first = self.request("GET", f"/api/v1/relationships?entity_id={root_id}&limit=2")
        self.assertEqual(status, 200)
        self.assertEqual(first["limit"], 2)
        self.assertEqual(first["offset"], 0)
        self.assertEqual(len(first["items"]), 2)
        status, second = self.request("GET", f"/api/v1/relationships?entity_id={root_id}&limit=2&offset=2")
        self.assertEqual(status, 200)
        self.assertEqual(len(second["items"]), 1)
        self.assertTrue(
            {item["id"] for item in first["items"]}.isdisjoint(
                {item["id"] for item in second["items"]}
            )
        )
        status, error = self.request("GET", f"/api/v1/relationships?entity_id={root_id}&limit=201")
        self.assertEqual(status, 422)



    def test_evidence_records_and_review_history_api(self) -> None:
        status, source = self.request(
            "POST", "/api/v1/entities", {"name": "Evidence API source", "kind": "condition"}
        )
        self.assertEqual(status, 201)
        status, target = self.request(
            "POST", "/api/v1/entities", {"name": "Evidence API target", "kind": "symptom"}
        )
        self.assertEqual(status, 201)
        status, relationship = self.request("POST", "/api/v1/relationships", {
            "source_id": source["item"]["id"],
            "target_id": target["item"]["id"],
            "relation_type": "associated_with",
        })
        self.assertEqual(status, 201)
        relationship_id = relationship["item"]["id"]

        status, created = self.request(
            "POST", f"/api/v1/relationships/{relationship_id}/evidence", {
                "title": "Illustrative systematic review",
                "evidence_type": "systematic_review",
                "source_name": "Example Journal",
                "doi": "10.1000/merit.api.evidence",
                "published_year": 2025,
                "evidence_grade": "moderate",
                "grade_rationale": "Example user-supplied rating, not a clinical assessment.",
            }
        )
        self.assertEqual(status, 201)
        evidence_id = created["item"]["id"]
        self.assertEqual(created["item"]["review_status"], "unreviewed")

        status, listed = self.request(
            "GET", f"/api/v1/relationships/{relationship_id}/evidence?limit=10"
        )
        self.assertEqual(status, 200)
        self.assertEqual(len(listed["items"]), 1)
        self.assertEqual(listed["items"][0]["id"], evidence_id)

        status, fetched = self.request("GET", f"/api/v1/evidence/{evidence_id}")
        self.assertEqual(status, 200)
        self.assertEqual(fetched["item"]["doi"], "10.1000/merit.api.evidence")

        status, reviewed = self.request("POST", f"/api/v1/evidence/{evidence_id}/reviews", {
            "decision": "accepted_for_research",
            "reviewer": "API test reviewer",
            "notes": "Accepted for research indexing only.",
        })
        self.assertEqual(status, 201)
        self.assertEqual(reviewed["evidence"]["review_status"], "accepted_for_research")
        self.assertEqual(reviewed["review"]["previous_status"], "unreviewed")

        status, history = self.request("GET", f"/api/v1/evidence/{evidence_id}/reviews")
        self.assertEqual(status, 200)
        self.assertEqual(len(history["items"]), 1)
        self.assertEqual(history["items"][0]["reviewer"], "API test reviewer")

        status, stats = self.request("GET", "/api/v1/stats")
        self.assertEqual(status, 200)
        self.assertEqual(stats["evidence_count"], 1)
        self.assertEqual(stats["evidence_review_count"], 1)

        status, exported = self.request("GET", "/api/v1/export")
        self.assertEqual(status, 200)
        self.assertEqual(exported["schema_version"], 2)
        self.assertEqual(len(exported["evidence_records"]), 1)
        self.assertEqual(len(exported["evidence_reviews"]), 1)

    def test_evidence_api_rejects_invalid_and_duplicate_doi(self) -> None:
        status, source = self.request(
            "POST", "/api/v1/entities", {"name": "Evidence source", "kind": "condition"}
        )
        self.assertEqual(status, 201)
        status, target = self.request(
            "POST", "/api/v1/entities", {"name": "Evidence target", "kind": "symptom"}
        )
        self.assertEqual(status, 201)
        status, relationship = self.request("POST", "/api/v1/relationships", {
            "source_id": source["item"]["id"],
            "target_id": target["item"]["id"],
            "relation_type": "related_to",
        })
        relationship_id = relationship["item"]["id"]

        status, invalid = self.request(
            "POST", f"/api/v1/relationships/{relationship_id}/evidence", {
                "title": "Invalid DOI record", "evidence_type": "other", "doi": "not-a-doi",
            }
        )
        self.assertEqual(status, 422)
        self.assertEqual(invalid["status"], 422)
        status, created = self.request(
            "POST", f"/api/v1/relationships/{relationship_id}/evidence", {
                "title": "Valid DOI record", "evidence_type": "other", "doi": "10.1000/unique.api.doi",
            }
        )
        self.assertEqual(status, 201)
        self.assertEqual(created["item"]["review_status"], "unreviewed")
        status, conflict = self.request(
            "POST", f"/api/v1/relationships/{relationship_id}/evidence", {
                "title": "Duplicate DOI record", "evidence_type": "other", "doi": "10.1000/unique.api.doi",
            }
        )
        self.assertEqual(status, 409)
        self.assertEqual(conflict["status"], 409)

    def test_evidence_routes_require_authentication(self) -> None:
        status, result = self.request("GET", "/api/v1/evidence/00000000-0000-0000-0000-000000000000", auth=False)
        self.assertEqual(status, 401)
        self.assertIn("Authentication", result["error"])

    def test_stats_endpoint(self) -> None:
        self.request("POST", "/api/v1/entities", {"name": "Example condition", "kind": "condition"})
        status, stats = self.request("GET", "/api/v1/stats")
        self.assertEqual(status, 200)
        self.assertEqual(stats["entity_count"], 1)
        self.assertEqual(stats["entities_by_kind"]["condition"], 1)

    def test_invalid_json_oversized_request_and_content_type(self) -> None:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        connection.request("POST", "/api/v1/entities", body="{bad", headers={
            "Authorization": "Bearer " + "x" * 40, "Content-Type": "application/json",
        })
        response = connection.getresponse()
        self.assertEqual(response.status, 422)
        response.read()
        connection.close()

        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        connection.request("POST", "/api/v1/entities", body=json.dumps({"name": "x" * 2000}), headers={
            "Authorization": "Bearer " + "x" * 40, "Content-Type": "application/json",
        })
        response = connection.getresponse()
        self.assertEqual(response.status, 413)
        self.assertEqual(response.getheader("Connection"), "close")
        response.read()
        connection.close()

        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        connection.request("POST", "/api/v1/entities", body="{}", headers={
            "Authorization": "Bearer " + "x" * 40, "Content-Type": "text/plain",
        })
        response = connection.getresponse()
        self.assertEqual(response.status, 415)
        self.assertEqual(response.getheader("Connection"), "close")
        response.read()
        connection.close()

    def test_patch_delete_and_export_endpoints(self) -> None:
        status, result = self.request("POST", "/api/v1/entities", {"name": "Old concept", "kind": "condition"})
        self.assertEqual(status, 201)
        entity_id = result["item"]["id"]
        status, result = self.request("PATCH", f"/api/v1/entities/{entity_id}", {"name": "Updated concept"})
        self.assertEqual(status, 200)
        self.assertEqual(result["item"]["name"], "Updated concept")
        status, export = self.request("GET", "/api/v1/export")
        self.assertEqual(status, 200)
        self.assertIn(entity_id, {item["id"] for item in export["entities"]})
        status, result = self.request("DELETE", f"/api/v1/entities/{entity_id}")
        self.assertEqual(status, 200)
        self.assertTrue(result["deleted"])

    def test_missing_route_and_unknown_method_use_json_errors(self) -> None:
        status, result = self.request("GET", "/not-a-route")
        self.assertEqual(status, 404)
        self.assertEqual(result["error"], "Route not found.")
        status, result = self.request("PUT", "/api/v1/entities")
        self.assertEqual(status, 405)
        self.assertEqual(result["error"], "Method not allowed.")

    def test_query_string_field_count_is_bounded(self) -> None:
        query = "&".join(f"k{i}=v" for i in range(51))
        status, result = self.request("GET", f"/api/v1/entities?{query}")
        self.assertEqual(status, 422)
        self.assertIn("field limit", result["error"])

    def test_non_loopback_bind_requires_a_strong_key(self) -> None:
        with self.assertRaises(ValueError):
            create_server("0.0.0.0", 0, self.store)
        with self.assertRaises(ValueError):
            create_server("0.0.0.0", 0, self.store, api_key=" " * 40)
        server = create_server("0.0.0.0", 0, self.store, api_key="k" * 40)
        server.server_close()


if __name__ == "__main__":
    unittest.main()
