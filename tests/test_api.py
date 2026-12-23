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
        store = GraphStore(Path(self.temp_dir.name) / "api.db")
        self.server = create_server("127.0.0.1", 0, store, api_key="x" * 40, max_body_bytes=1024)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.port = self.server.server_address[1]

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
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

    def test_health_is_public_and_api_requires_authentication(self) -> None:
        status, health = self.request("GET", "/health", auth=False)
        self.assertEqual(status, 200)
        self.assertEqual(health["status"], "ok")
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

    def test_invalid_json_and_oversized_request(self) -> None:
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

    def test_missing_route(self) -> None:
        status, result = self.request("GET", "/not-a-route")
        self.assertEqual(status, 404)
        self.assertEqual(result["error"], "Route not found.")


if __name__ == "__main__":
    unittest.main()
