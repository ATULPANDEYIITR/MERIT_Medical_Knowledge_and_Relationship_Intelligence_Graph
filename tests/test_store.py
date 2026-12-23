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
        self.assertEqual(exported["schema_version"], 2)
        self.assertEqual(exported["entities"][0]["name"], "Migraine")



    def relationship(self) -> dict:
        source = self.entity("Evidence source concept")
        target = self.entity("Evidence target concept", "symptom")
        return self.store.create_relationship({
            "source_id": source["id"],
            "target_id": target["id"],
            "relation_type": "associated_with",
        })

    def test_evidence_record_creation_and_doi_deduplication(self) -> None:
        relationship = self.relationship()
        evidence = self.store.create_evidence(relationship["id"], {
            "title": "Illustrative research publication",
            "evidence_type": "systematic_review",
            "source_name": "Example Journal",
            "doi": "https://doi.org/10.1000/Example.DOI",
            "published_year": 2024,
            "citation": "Author A. Illustrative research publication. Example Journal. 2024.",
        })
        self.assertEqual(evidence["doi"], "10.1000/Example.DOI")
        self.assertEqual(evidence["review_status"], "unreviewed")
        self.assertEqual(evidence["evidence_grade"], "not_assessed")
        with self.assertRaises(ConflictError):
            self.store.create_evidence(relationship["id"], {
                "title": "Duplicate DOI entry",
                "evidence_type": "other",
                "doi": "10.1000/example.doi",
            })
        self.assertEqual(len(self.store.list_evidence(relationship["id"])), 1)

    def test_evidence_validation_rejects_invalid_doi_year_and_type(self) -> None:
        relationship = self.relationship()
        invalid_payloads = [
            {"title": "Bad DOI", "evidence_type": "other", "doi": "not-a-doi"},
            {"title": "Bad year", "evidence_type": "other", "published_year": True},
            {"title": "Out of range", "evidence_type": "other", "published_year": 999},
            {"title": "Bad type", "evidence_type": "patient_record"},
            {"title": "Unknown", "evidence_type": "other", "patient_id": "not-allowed"},
            {"title": "Bad URL", "evidence_type": "other", "url": "javascript:alert(1)"},
        ]
        for payload in invalid_payloads:
            with self.subTest(payload=payload), self.assertRaises(ValidationError):
                self.store.create_evidence(relationship["id"], payload)

    def test_evidence_requires_an_existing_relationship(self) -> None:
        with self.assertRaises(NotFoundError):
            self.store.create_evidence("00000000-0000-0000-0000-000000000000", {
                "title": "Unattached evidence",
                "evidence_type": "other",
            })

    def test_evidence_review_history_is_append_only_and_tracks_transitions(self) -> None:
        relationship = self.relationship()
        evidence = self.store.create_evidence(relationship["id"], {
            "title": "Research source for review history",
            "evidence_type": "cohort_study",
        })
        first = self.store.review_evidence(evidence["id"], {
            "decision": "accepted_for_research",
            "reviewer": "Research reviewer A",
            "notes": "Accepted for research indexing; no clinical validation implied.",
        })
        self.assertEqual(first["evidence"]["review_status"], "accepted_for_research")
        self.assertEqual(first["review"]["previous_status"], "unreviewed")
        second = self.store.review_evidence(evidence["id"], {
            "decision": "needs_more_information",
            "reviewer": "Research reviewer B",
            "notes": "Request full-text source and methods.",
        })
        self.assertEqual(second["evidence"]["review_status"], "needs_more_information")
        history = self.store.list_evidence_reviews(evidence["id"])
        self.assertEqual(len(history), 2)
        self.assertEqual(history[0]["new_status"], "accepted_for_research")
        self.assertEqual(history[1]["previous_status"], "accepted_for_research")
        self.assertEqual(history[1]["new_status"], "needs_more_information")

    def test_evidence_review_rejects_unknown_decisions_and_missing_reviewer(self) -> None:
        relationship = self.relationship()
        evidence = self.store.create_evidence(relationship["id"], {
            "title": "Research source",
            "evidence_type": "other",
        })
        for payload in (
            {"decision": "clinically_verified", "reviewer": "Reviewer"},
            {"decision": "rejected"},
            {"decision": "rejected", "reviewer": "Reviewer", "extra": "not allowed"},
        ):
            with self.subTest(payload=payload), self.assertRaises(ValidationError):
                self.store.review_evidence(evidence["id"], payload)

    def test_evidence_and_review_records_are_included_in_export_and_stats(self) -> None:
        relationship = self.relationship()
        evidence = self.store.create_evidence(relationship["id"], {
            "title": "Exported source",
            "evidence_type": "clinical_guideline",
            "evidence_grade": "moderate",
        })
        self.store.review_evidence(evidence["id"], {
            "decision": "accepted_for_research",
            "reviewer": "Reviewer",
        })
        exported = self.store.export_data()
        self.assertEqual(exported["schema_version"], 2)
        self.assertEqual(len(exported["evidence_records"]), 1)
        self.assertEqual(len(exported["evidence_reviews"]), 1)
        stats = self.store.stats()
        self.assertEqual(stats["evidence_count"], 1)
        self.assertEqual(stats["evidence_review_count"], 1)
        self.assertEqual(stats["evidence_by_review_status"], {"accepted_for_research": 1})

    def test_deleting_relationship_cascades_evidence_and_review_history(self) -> None:
        relationship = self.relationship()
        evidence = self.store.create_evidence(relationship["id"], {
            "title": "Cascaded source",
            "evidence_type": "other",
        })
        self.store.review_evidence(evidence["id"], {
            "decision": "rejected",
            "reviewer": "Reviewer",
        })
        self.store.delete_relationship(relationship["id"])
        with sqlite3.connect(self.store.database_path) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM evidence_records").fetchone()[0], 0)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM evidence_reviews").fetchone()[0], 0)

    def test_version_one_database_migrates_without_losing_graph_data(self) -> None:
        path = Path(self.temp_dir.name) / "legacy-v1.db"
        entity_a = "11111111-1111-4111-8111-111111111111"
        relationship_id = "33333333-3333-4333-8333-333333333333"
        with sqlite3.connect(path) as connection:
            connection.executescript("""
                CREATE TABLE entities (
                    id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL,
                    description TEXT, source TEXT, source_url TEXT,
                    properties_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                CREATE INDEX idx_entities_kind_name ON entities(kind, name COLLATE NOCASE);
                CREATE TABLE relationships (
                    id TEXT PRIMARY KEY,
                    source_id TEXT NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
                    target_id TEXT NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
                    relation_type TEXT NOT NULL, description TEXT, evidence_source TEXT,
                    evidence_url TEXT, created_at TEXT NOT NULL,
                    UNIQUE(source_id, target_id, relation_type), CHECK(source_id <> target_id)
                );
                CREATE INDEX idx_relationships_source ON relationships(source_id);
                CREATE INDEX idx_relationships_target ON relationships(target_id);
                INSERT INTO entities VALUES(
                    '11111111-1111-4111-8111-111111111111','Legacy source','condition',
                    NULL,NULL,NULL,'{}','2026-01-01T00:00:00Z','2026-01-01T00:00:00Z'
                );
                INSERT INTO entities VALUES(
                    '22222222-2222-4222-8222-222222222222','Legacy target','symptom',
                    NULL,NULL,NULL,'{}','2026-01-01T00:00:00Z','2026-01-01T00:00:00Z'
                );
                INSERT INTO relationships VALUES(
                    '33333333-3333-4333-8333-333333333333',
                    '11111111-1111-4111-8111-111111111111',
                    '22222222-2222-4222-8222-222222222222',
                    'associated_with',NULL,'Legacy provenance',NULL,'2026-01-01T00:00:00Z'
                );
                PRAGMA user_version = 1;
            """)
        migrated = GraphStore(path)
        try:
            self.assertEqual(migrated.health()["schema_version"], 2)
            self.assertEqual(migrated.get_entity(entity_a)["name"], "Legacy source")
            self.assertEqual(migrated.list_relationships()[0]["evidence_source"], "Legacy provenance")
            created = migrated.create_evidence(relationship_id, {
                "title": "Evidence added after migration",
                "evidence_type": "other",
            })
            self.assertEqual(created["relationship_id"], relationship_id)
        finally:
            migrated.close()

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
            self.assertEqual(memory_store.health()["schema_version"], 2)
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
