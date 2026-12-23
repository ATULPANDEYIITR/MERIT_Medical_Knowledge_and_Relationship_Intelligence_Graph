from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from src.merit.store import (
    MAX_GRAPH_NODES,
    MAX_GRAPH_RELATIONSHIPS,
    ConflictError,
    GraphStore,
    NotFoundError,
    ValidationError,
)


class GraphStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.store = GraphStore(Path(self.temp_dir.name) / "test.db")

    def tearDown(self) -> None:
        self.store.close()
        self.temp_dir.cleanup()

    def entity(self, name: str, kind: str = "condition") -> dict:
        return self.store.create_entity({"name": name, "kind": kind})

    def test_entity_create_read_update_and_search(self) -> None:
        created = self.store.create_entity({
            "name": "Type 2 diabetes", "kind": "condition", "description": "A metabolic condition",
            "source": "Example source", "source_url": "https://example.org/diabetes",
            "properties": {"ontology_id": "TEST:001", "verified": True},
        })
        self.assertEqual(created["name"], "Type 2 diabetes")
        self.assertEqual(created["properties"]["ontology_id"], "TEST:001")
        self.assertEqual(self.store.get_entity(created["id"])["id"], created["id"])
        self.assertEqual([item["id"] for item in self.store.list_entities(query="metabolic")], [created["id"]])
        updated = self.store.update_entity(created["id"], {"description": "Updated description"})
        self.assertEqual(updated["description"], "Updated description")
        self.assertEqual(updated["name"], "Type 2 diabetes")

    def test_entity_validation_rejects_unknown_kind_and_bad_url(self) -> None:
        with self.assertRaises(ValidationError):
            self.entity("Unknown", "patient")
        for url in (
            "javascript:alert(1)",
            "https://example.org:99999/reference",
            "https://user:password@example.org/reference",
            "https:///missing-host",
        ):
            with self.subTest(url=url), self.assertRaises(ValidationError):
                self.store.create_entity({"name": "Bad source", "kind": "condition", "source_url": url})
        with self.assertRaises(ValidationError):
            self.store.create_entity({"name": "Extra", "kind": "condition", "patient_id": "secret"})
        with self.assertRaises(ValidationError):
            self.store.create_entity({"name": "Null\x00byte", "kind": "condition"})

    def test_relationship_uniqueness_and_graph_traversal(self) -> None:
        condition = self.entity("Asthma")
        symptom = self.entity("Wheezing", "symptom")
        medication = self.entity("Example inhaler", "medication")
        first = self.store.create_relationship({
            "source_id": medication["id"], "target_id": condition["id"], "relation_type": "treats",
            "evidence_source": "Example guideline",
        })
        self.store.create_relationship({
            "source_id": symptom["id"], "target_id": condition["id"], "relation_type": "symptom_of",
        })
        with self.assertRaises(ConflictError):
            self.store.create_relationship({
                "source_id": medication["id"], "target_id": condition["id"], "relation_type": "treats",
            })
        graph = self.store.graph(condition["id"], depth=1)
        self.assertEqual({item["id"] for item in graph["entities"]}, {condition["id"], symptom["id"], medication["id"]})
        self.assertEqual(len(graph["relationships"]), 2)
        self.assertEqual(first["relation_type"], "treats")

    def test_relationship_rejects_missing_nodes_and_self_links(self) -> None:
        entity = self.entity("Hypertension")
        with self.assertRaises(NotFoundError):
            self.store.create_relationship({
                "source_id": entity["id"], "target_id": "00000000-0000-0000-0000-000000000000",
                "relation_type": "associated_with",
            })
        with self.assertRaises(ValidationError):
            self.store.create_relationship({
                "source_id": entity["id"], "target_id": entity["id"], "relation_type": "associated_with",
            })

    def test_delete_entity_cascades_relationships(self) -> None:
        source = self.entity("Drug", "medication")
        target = self.entity("Condition")
        self.store.create_relationship({
            "source_id": source["id"], "target_id": target["id"], "relation_type": "treats",
        })
        self.store.delete_entity(source["id"])
        self.assertEqual(self.store.list_relationships(), [])
        with self.assertRaises(NotFoundError):
            self.store.get_entity(source["id"])

    def test_limits_and_missing_graph_root(self) -> None:
        with self.assertRaises(ValidationError):
            self.store.list_entities(limit=201)
        with self.assertRaises(NotFoundError):
            self.store.graph("00000000-0000-0000-0000-000000000000")
        entity = self.entity("Bounded graph")
        with self.assertRaises(ValidationError):
            self.store.graph(entity["id"], max_nodes=0)
        with self.assertRaises(ValidationError):
            self.store.graph(entity["id"], max_nodes=MAX_GRAPH_NODES + 1)

    def test_graph_traverses_multiple_hops_without_repeating_nodes(self) -> None:
        one = self.entity("Concept one")
        two = self.entity("Concept two", "symptom")
        three = self.entity("Concept three", "test")
        self.store.create_relationship({"source_id": one["id"], "target_id": two["id"], "relation_type": "related_to"})
        self.store.create_relationship({"source_id": two["id"], "target_id": three["id"], "relation_type": "tests_for"})
        depth_one = self.store.graph(one["id"], depth=1)
        depth_two = self.store.graph(one["id"], depth=2)
        self.assertEqual(len(depth_one["entities"]), 2)
        self.assertEqual(len(depth_two["entities"]), 3)
        with self.assertRaises(ValidationError):
            self.store.graph(one["id"], depth=6)


    def test_relationship_listing_is_paginated(self) -> None:
        root = self.entity("Root concept")
        targets = [self.entity(f"Target {index}", "symptom") for index in range(3)]
        for target in targets:
            self.store.create_relationship({
                "source_id": root["id"],
                "target_id": target["id"],
                "relation_type": "related_to",
            })
        first_page = self.store.list_relationships(entity_id=root["id"], limit=2)
        second_page = self.store.list_relationships(entity_id=root["id"], limit=2, offset=2)
        self.assertEqual(len(first_page), 2)
        self.assertEqual(len(second_page), 1)
        self.assertTrue({edge["id"] for edge in first_page}.isdisjoint({edge["id"] for edge in second_page}))
        with self.assertRaises(ValidationError):
            self.store.list_relationships(limit=201)

    def test_graph_relationship_limit_is_enforced(self) -> None:
        root = self.entity("Relationship limit root")
        targets = [self.entity(f"Neighbor {index}", "symptom") for index in range(2)]
        for target in targets:
            self.store.create_relationship({
                "source_id": root["id"],
                "target_id": target["id"],
                "relation_type": "related_to",
            })
        with self.assertRaises(ValidationError):
            self.store.graph(root["id"], max_relationships=1)
        with self.assertRaises(ValidationError):
            self.store.graph(root["id"], max_relationships=MAX_GRAPH_RELATIONSHIPS + 1)

    def test_export_is_not_truncated_at_one_page(self) -> None:
        for index in range(205):
            self.entity(f"Concept {index:03d}")
        self.assertEqual(len(self.store.export_data()["entities"]), 205)

    def test_export_contains_schema_version_and_graph(self) -> None:
        self.entity("Migraine")
        exported = self.store.export_data()
        self.assertEqual(exported["schema_version"], 1)
        self.assertEqual(exported["entities"][0]["name"], "Migraine")

    def test_stats_report_total_and_per_kind_counts(self) -> None:
        self.entity("Migraine")
        self.entity("Asthma")
        self.entity("Wheezing", "symptom")
        stats = self.store.stats()
        self.assertEqual(stats["entity_count"], 3)
        self.assertEqual(stats["relationship_count"], 0)
        self.assertEqual(stats["entities_by_kind"], {"condition": 2, "symptom": 1})

    def test_shared_in_memory_database_survives_between_operations(self) -> None:
        memory_store = GraphStore(":memory:")
        try:
            created = memory_store.create_entity({"name": "Memory concept", "kind": "condition"})
            self.assertEqual(memory_store.get_entity(created["id"])["name"], "Memory concept")
            self.assertEqual(memory_store.health()["schema_version"], 1)
        finally:
            memory_store.close()
        with self.assertRaises(RuntimeError):
            memory_store.health()

    def test_newer_database_schema_is_rejected_without_downgrade(self) -> None:
        path = Path(self.temp_dir.name) / "future.db"
        with sqlite3.connect(path) as connection:
            connection.execute("PRAGMA user_version = 99")
        with self.assertRaises(RuntimeError):
            GraphStore(path)
        with sqlite3.connect(path) as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 99)


if __name__ == "__main__":
    unittest.main()
