"""SQLite persistence and domain validation for the MERIT knowledge graph."""
from __future__ import annotations

import json
import re
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

ENTITY_KINDS = frozenset({
    "condition", "symptom", "medication", "procedure", "test", "gene",
    "anatomy", "guideline", "organism", "pathway", "other",
})
RELATIONSHIP_TYPES = frozenset({
    "treats", "symptom_of", "associated_with", "causes", "diagnosed_by",
    "contraindicated_with", "interacts_with", "part_of", "tests_for",
    "recommends", "related_to",
})
MAX_GRAPH_NODES = 200
MAX_GRAPH_RELATIONSHIPS = 1000
MAX_EVIDENCE_RECORDS_PER_PAGE = 200
EVIDENCE_TYPES = frozenset({
    "clinical_guideline", "systematic_review", "meta_analysis", "randomized_trial",
    "non_randomized_trial", "cohort_study", "case_control", "cross_sectional",
    "case_series", "case_report", "narrative_review", "textbook", "other",
})
EVIDENCE_GRADES = frozenset({"not_assessed", "high", "moderate", "low", "very_low"})
EVIDENCE_REVIEW_STATUSES = frozenset({
    "unreviewed", "accepted_for_research", "rejected", "needs_more_information",
})
EVIDENCE_REVIEW_DECISIONS = frozenset({
    "accepted_for_research", "rejected", "needs_more_information",
})
SCHEMA_VERSION = 2


class ValidationError(ValueError):
    """Raised when user input violates the domain contract."""


class NotFoundError(LookupError):
    """Raised when a requested graph object does not exist."""


class ConflictError(RuntimeError):
    """Raised when a graph write conflicts with an existing object."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _text(value: Any, field: str, maximum: int, *, required: bool = False) -> str | None:
    if value is None:
        if required:
            raise ValidationError(f"'{field}' is required.")
        return None
    if not isinstance(value, str):
        raise ValidationError(f"'{field}' must be a string.")
    cleaned = value.strip()
    if required and not cleaned:
        raise ValidationError(f"'{field}' must not be empty.")
    if len(cleaned) > maximum:
        raise ValidationError(f"'{field}' must be at most {maximum} characters.")
    if "\x00" in cleaned:
        raise ValidationError(f"'{field}' must not contain a NUL character.")
    return cleaned or None


def _url(value: Any, field: str) -> str | None:
    cleaned = _text(value, field, 2048)
    if cleaned is None:
        return None
    try:
        parsed = urlparse(cleaned)
        hostname = parsed.hostname
        _ = parsed.port
    except ValueError as exc:
        raise ValidationError(f"'{field}' must be a valid absolute HTTP or HTTPS URL.") from exc
    if (
        parsed.scheme not in {"http", "https"}
        or not hostname
        or parsed.username is not None
        or parsed.password is not None
    ):
        raise ValidationError(f"'{field}' must be an absolute HTTP or HTTPS URL without embedded credentials.")
    return cleaned


def _json_object(value: Any, field: str) -> str:
    if not isinstance(value, dict):
        raise ValidationError(f"'{field}' must be a JSON object.")
    try:
        return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True)
    except (TypeError, ValueError, RecursionError) as exc:
        raise ValidationError(f"'{field}' must contain JSON-compatible values.") from exc


def _identifier(value: Any, field: str) -> str:
    cleaned = _text(value, field, 36, required=True)
    try:
        return str(uuid.UUID(cleaned))
    except (ValueError, AttributeError) as exc:
        raise ValidationError(f"'{field}' must be a valid UUID.") from exc


def validate_entity(payload: Any, *, partial: bool = False) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValidationError("Request body must be a JSON object.")
    allowed = {"name", "kind", "description", "source", "source_url", "properties"}
    unknown = set(payload) - allowed
    if unknown:
        raise ValidationError(f"Unknown entity fields: {', '.join(sorted(unknown))}.")
    if not partial and not {"name", "kind"}.issubset(payload):
        raise ValidationError("'name' and 'kind' are required.")
    result: dict[str, Any] = {}
    if "name" in payload:
        result["name"] = _text(payload["name"], "name", 200, required=True)
    if "kind" in payload:
        kind = _text(payload["kind"], "kind", 40, required=True)
        if kind not in ENTITY_KINDS:
            raise ValidationError(f"'kind' must be one of: {', '.join(sorted(ENTITY_KINDS))}.")
        result["kind"] = kind
    for field, limit in (("description", 4000), ("source", 200)):
        if field in payload:
            result[field] = _text(payload[field], field, limit)
    if "source_url" in payload:
        result["source_url"] = _url(payload["source_url"], "source_url")
    if "properties" in payload:
        result["properties"] = _json_object(payload["properties"], "properties")
    return result


def validate_relationship(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValidationError("Request body must be a JSON object.")
    allowed = {"source_id", "target_id", "relation_type", "description", "evidence_source", "evidence_url"}
    unknown = set(payload) - allowed
    if unknown:
        raise ValidationError(f"Unknown relationship fields: {', '.join(sorted(unknown))}.")
    required = {"source_id", "target_id", "relation_type"}
    if not required.issubset(payload):
        raise ValidationError("'source_id', 'target_id' and 'relation_type' are required.")
    source_id = _identifier(payload["source_id"], "source_id")
    target_id = _identifier(payload["target_id"], "target_id")
    if source_id == target_id:
        raise ValidationError("A relationship cannot connect an entity to itself.")
    relation_type = _text(payload["relation_type"], "relation_type", 50, required=True)
    if relation_type not in RELATIONSHIP_TYPES:
        raise ValidationError(f"'relation_type' must be one of: {', '.join(sorted(RELATIONSHIP_TYPES))}.")
    return {
        "source_id": source_id,
        "target_id": target_id,
        "relation_type": relation_type,
        "description": _text(payload.get("description"), "description", 2000),
        "evidence_source": _text(payload.get("evidence_source"), "evidence_source", 200),
        "evidence_url": _url(payload.get("evidence_url"), "evidence_url"),
    }


def validate_evidence_record(payload: Any) -> dict[str, Any]:
    """Validate a structured source record attached to one graph relationship."""
    if not isinstance(payload, dict):
        raise ValidationError("Request body must be a JSON object.")
    allowed = {
        "title", "evidence_type", "source_name", "citation", "doi",
        "url", "published_year", "evidence_grade", "grade_rationale",
    }
    unknown = set(payload) - allowed
    if unknown:
        raise ValidationError(f"Unknown evidence fields: {', '.join(sorted(unknown))}.")
    if not {"title", "evidence_type"}.issubset(payload):
        raise ValidationError("'title' and 'evidence_type' are required.")

    title = _text(payload["title"], "title", 500, required=True)
    evidence_type = _text(payload["evidence_type"], "evidence_type", 40, required=True)
    if evidence_type not in EVIDENCE_TYPES:
        raise ValidationError(f"'evidence_type' must be one of: {', '.join(sorted(EVIDENCE_TYPES))}.")

    doi = _text(payload.get("doi"), "doi", 255)
    if doi:
        doi = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", doi, flags=re.IGNORECASE)
        if not re.fullmatch(r"10\.\d{4,9}/\S+", doi, flags=re.IGNORECASE):
            raise ValidationError("'doi' must be a valid DOI identifier.")
    published_year = payload.get("published_year")
    if published_year is not None:
        if isinstance(published_year, bool) or not isinstance(published_year, int):
            raise ValidationError("'published_year' must be an integer.")
        if not 1000 <= published_year <= 2100:
            raise ValidationError("'published_year' must be between 1000 and 2100.")

    evidence_grade = _text(payload.get("evidence_grade", "not_assessed"), "evidence_grade", 20, required=True)
    if evidence_grade not in EVIDENCE_GRADES:
        raise ValidationError(f"'evidence_grade' must be one of: {', '.join(sorted(EVIDENCE_GRADES))}.")

    return {
        "title": title,
        "evidence_type": evidence_type,
        "source_name": _text(payload.get("source_name"), "source_name", 200),
        "citation": _text(payload.get("citation"), "citation", 3000),
        "doi": doi,
        "url": _url(payload.get("url"), "url"),
        "published_year": published_year,
        "evidence_grade": evidence_grade,
        "grade_rationale": _text(payload.get("grade_rationale"), "grade_rationale", 2000),
    }


def validate_evidence_review(payload: Any) -> dict[str, Any]:
    """Validate a human-attributed research intake decision."""
    if not isinstance(payload, dict):
        raise ValidationError("Request body must be a JSON object.")
    allowed = {"decision", "reviewer", "notes"}
    unknown = set(payload) - allowed
    if unknown:
        raise ValidationError(f"Unknown review fields: {', '.join(sorted(unknown))}.")
    if not {"decision", "reviewer"}.issubset(payload):
        raise ValidationError("'decision' and 'reviewer' are required.")
    decision = _text(payload["decision"], "decision", 40, required=True)
    if decision not in EVIDENCE_REVIEW_DECISIONS:
        raise ValidationError(
            f"'decision' must be one of: {', '.join(sorted(EVIDENCE_REVIEW_DECISIONS))}."
        )
    return {
        "decision": decision,
        "reviewer": _text(payload["reviewer"], "reviewer", 200, required=True),
        "notes": _text(payload.get("notes"), "notes", 2000),
    }



class GraphStore:
    """SQLite graph store with serialized short-lived connections."""

    def __init__(self, database_path: str | Path):
        requested_path = str(database_path)
        self._lock = threading.RLock()
        self._is_memory = requested_path == ":memory:"
        self.database_path = (
            f"file:merit-{uuid.uuid4()}?mode=memory&cache=shared"
            if self._is_memory else requested_path
        )
        self._anchor_connection: sqlite3.Connection | None = None
        self._closed = False
        if not self._is_memory:
            Path(self.database_path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
        else:
            # A keeper connection makes a shared in-memory database survive between operations.
            self._anchor_connection = self._connect()
        try:
            self.initialize()
        except Exception:
            self.close()
            raise

    def _connect(self) -> sqlite3.Connection:
        if self._closed:
            raise RuntimeError("GraphStore is closed.")
        connection = sqlite3.connect(
            self.database_path,
            timeout=10,
            uri=self._is_memory,
        )
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 10000")
        connection.execute("PRAGMA synchronous = NORMAL")
        return connection

    @contextmanager
    def _connection(self):
        with self._lock:
            connection = self._connect()
            try:
                yield connection
                connection.commit()
            except Exception:
                connection.rollback()
                raise
            finally:
                connection.close()

    def initialize(self) -> None:
        base_schema = """
        CREATE TABLE IF NOT EXISTS entities (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            description TEXT,
            source TEXT,
            source_url TEXT,
            properties_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_entities_kind_name ON entities(kind, name COLLATE NOCASE);
        CREATE TABLE IF NOT EXISTS relationships (
            id TEXT PRIMARY KEY,
            source_id TEXT NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
            target_id TEXT NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
            relation_type TEXT NOT NULL,
            description TEXT,
            evidence_source TEXT,
            evidence_url TEXT,
            created_at TEXT NOT NULL,
            UNIQUE(source_id, target_id, relation_type),
            CHECK(source_id <> target_id)
        );
        CREATE INDEX IF NOT EXISTS idx_relationships_source ON relationships(source_id);
        CREATE INDEX IF NOT EXISTS idx_relationships_target ON relationships(target_id);
        """
        evidence_schema = """
        CREATE TABLE IF NOT EXISTS evidence_records (
            id TEXT PRIMARY KEY,
            relationship_id TEXT NOT NULL REFERENCES relationships(id) ON DELETE CASCADE,
            title TEXT NOT NULL,
            evidence_type TEXT NOT NULL,
            source_name TEXT,
            citation TEXT,
            doi TEXT,
            url TEXT,
            published_year INTEGER,
            evidence_grade TEXT NOT NULL DEFAULT 'not_assessed',
            grade_rationale TEXT,
            review_status TEXT NOT NULL DEFAULT 'unreviewed',
            last_reviewed_by TEXT,
            last_reviewed_at TEXT,
            created_at TEXT NOT NULL,
            CHECK(evidence_type IN ('clinical_guideline','systematic_review','meta_analysis','randomized_trial','non_randomized_trial','cohort_study','case_control','cross_sectional','case_series','case_report','narrative_review','textbook','other')),
            CHECK(evidence_grade IN ('not_assessed','high','moderate','low','very_low')),
            CHECK(review_status IN ('unreviewed','accepted_for_research','rejected','needs_more_information')),
            CHECK(published_year IS NULL OR published_year BETWEEN 1000 AND 2100)
        );
        CREATE UNIQUE INDEX IF NOT EXISTS idx_evidence_relationship_doi
            ON evidence_records(relationship_id, doi COLLATE NOCASE) WHERE doi IS NOT NULL;
        CREATE INDEX IF NOT EXISTS idx_evidence_relationship_created
            ON evidence_records(relationship_id, created_at, id);
        CREATE INDEX IF NOT EXISTS idx_evidence_review_status
            ON evidence_records(review_status, created_at);
        CREATE TABLE IF NOT EXISTS evidence_reviews (
            id TEXT PRIMARY KEY,
            evidence_id TEXT NOT NULL REFERENCES evidence_records(id) ON DELETE CASCADE,
            previous_status TEXT NOT NULL,
            new_status TEXT NOT NULL,
            reviewer TEXT NOT NULL,
            notes TEXT,
            created_at TEXT NOT NULL,
            CHECK(previous_status IN ('unreviewed','accepted_for_research','rejected','needs_more_information')),
            CHECK(new_status IN ('accepted_for_research','rejected','needs_more_information'))
        );
        CREATE INDEX IF NOT EXISTS idx_evidence_reviews_evidence_created
            ON evidence_reviews(evidence_id, created_at, id);
        """
        with self._connection() as connection:
            if not self._is_memory:
                connection.execute("PRAGMA journal_mode = WAL")
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            if version > SCHEMA_VERSION:
                raise RuntimeError(
                    f"Database schema version {version} is newer than this application supports "
                    f"({SCHEMA_VERSION}). Upgrade MERIT before opening this database."
                )
            if version < 1:
                connection.executescript(
                    "BEGIN IMMEDIATE;\n"
                    + base_schema
                    + "\nPRAGMA user_version = 1;\nCOMMIT;"
                )
                version = 1
            if version < 2:
                connection.executescript(
                    "BEGIN IMMEDIATE;\n"
                    + evidence_schema
                    + "\nPRAGMA user_version = 2;\nCOMMIT;"
                )

    def close(self) -> None:
        """Close the store and release any keeper connection for an in-memory database."""
        with self._lock:
            if self._closed:
                return
            self._closed = True
            if self._anchor_connection is not None:
                self._anchor_connection.close()
                self._anchor_connection = None

    @staticmethod
    def _entity(row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        item["properties"] = json.loads(item.pop("properties_json"))
        return item

    @staticmethod
    def _relationship(row: sqlite3.Row) -> dict[str, Any]:
        return dict(row)

    def health(self) -> dict[str, Any]:
        with self._connection() as connection:
            connection.execute("SELECT 1").fetchone()
            version = connection.execute("PRAGMA user_version").fetchone()[0]
        return {"status": "ok", "schema_version": version}

    def create_entity(self, payload: Any) -> dict[str, Any]:
        values = validate_entity(payload)
        now, identifier = utc_now(), str(uuid.uuid4())
        with self._connection() as connection:
            connection.execute(
                "INSERT INTO entities(id,name,kind,description,source,source_url,properties_json,created_at,updated_at) "
                "VALUES(?,?,?,?,?,?,?,?,?)",
                (identifier, values["name"], values["kind"], values.get("description"), values.get("source"),
                 values.get("source_url"), values.get("properties", "{}"), now, now),
            )
            row = connection.execute("SELECT * FROM entities WHERE id=?", (identifier,)).fetchone()
            return self._entity(row)

    def get_entity(self, entity_id: str) -> dict[str, Any]:
        identifier = _identifier(entity_id, "entity_id")
        with self._connection() as connection:
            row = connection.execute("SELECT * FROM entities WHERE id=?", (identifier,)).fetchone()
        if row is None:
            raise NotFoundError("Entity not found.")
        return self._entity(row)

    def list_entities(self, *, kind: str | None = None, query: str | None = None,
                      limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
        if not 1 <= limit <= 200 or offset < 0:
            raise ValidationError("'limit' must be 1-200 and 'offset' must be non-negative.")
        clauses: list[str] = []
        parameters: list[Any] = []
        if kind:
            cleaned_kind = _text(kind, "kind", 40, required=True)
            if cleaned_kind not in ENTITY_KINDS:
                raise ValidationError("Unsupported entity kind.")
            clauses.append("kind=?")
            parameters.append(cleaned_kind)
        if query:
            cleaned_query = _text(query, "q", 200, required=True)
            escaped = cleaned_query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            clauses.append("(name LIKE ? ESCAPE '\\' OR description LIKE ? ESCAPE '\\')")
            parameters.extend([f"%{escaped}%", f"%{escaped}%"])
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._connection() as connection:
            rows = connection.execute(
                f"SELECT * FROM entities {where} ORDER BY name COLLATE NOCASE, id LIMIT ? OFFSET ?",
                (*parameters, limit, offset),
            ).fetchall()
        return [self._entity(row) for row in rows]

    def update_entity(self, entity_id: str, payload: Any) -> dict[str, Any]:
        changes = validate_entity(payload, partial=True)
        if not changes:
            raise ValidationError("At least one supported field must be supplied.")
        identifier, now = _identifier(entity_id, "entity_id"), utc_now()
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            current_row = connection.execute("SELECT * FROM entities WHERE id=?", (identifier,)).fetchone()
            if current_row is None:
                raise NotFoundError("Entity not found.")
            current = self._entity(current_row)
            merged = {
                "name": current["name"], "kind": current["kind"], "description": current["description"],
                "source": current["source"], "source_url": current["source_url"], "properties": current["properties"],
            }
            merged.update({k: json.loads(v) if k == "properties" else v for k, v in changes.items()})
            values = validate_entity(merged)
            connection.execute(
                "UPDATE entities SET name=?,kind=?,description=?,source=?,source_url=?,properties_json=?,updated_at=? WHERE id=?",
                (values["name"], values["kind"], values.get("description"), values.get("source"),
                 values.get("source_url"), values.get("properties", "{}"), now, identifier),
            )
            row = connection.execute("SELECT * FROM entities WHERE id=?", (identifier,)).fetchone()
            return self._entity(row)

    def delete_entity(self, entity_id: str) -> None:
        identifier = _identifier(entity_id, "entity_id")
        with self._connection() as connection:
            cursor = connection.execute("DELETE FROM entities WHERE id=?", (identifier,))
            if cursor.rowcount == 0:
                raise NotFoundError("Entity not found.")

    def create_relationship(self, payload: Any) -> dict[str, Any]:
        values = validate_relationship(payload)
        identifier, now = str(uuid.uuid4()), utc_now()
        try:
            with self._connection() as connection:
                connection.execute(
                    "INSERT INTO relationships(id,source_id,target_id,relation_type,description,evidence_source,evidence_url,created_at) "
                    "VALUES(?,?,?,?,?,?,?,?)",
                    (identifier, values["source_id"], values["target_id"], values["relation_type"],
                     values.get("description"), values.get("evidence_source"), values.get("evidence_url"), now),
                )
                row = connection.execute("SELECT * FROM relationships WHERE id=?", (identifier,)).fetchone()
                return self._relationship(row)
        except sqlite3.IntegrityError as exc:
            message = str(exc).lower()
            if "foreign key" in message:
                raise NotFoundError("Source or target entity not found.") from exc
            raise ConflictError("This relationship already exists or violates a graph constraint.") from exc

    def list_relationships(
        self,
        *,
        entity_id: str | None = None,
        relation_type: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        if not 1 <= limit <= 200 or offset < 0:
            raise ValidationError("'limit' must be 1-200 and 'offset' must be non-negative.")
        clauses: list[str] = []
        parameters: list[Any] = []
        if entity_id:
            identifier = _identifier(entity_id, "entity_id")
            clauses.append("(source_id=? OR target_id=?)")
            parameters.extend([identifier, identifier])
        if relation_type:
            cleaned = _text(relation_type, "relation_type", 50, required=True)
            if cleaned not in RELATIONSHIP_TYPES:
                raise ValidationError("Unsupported relationship type.")
            clauses.append("relation_type=?")
            parameters.append(cleaned)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._connection() as connection:
            rows = connection.execute(
                f"SELECT * FROM relationships {where} ORDER BY created_at,id LIMIT ? OFFSET ?",
                (*parameters, limit, offset),
            ).fetchall()
        return [self._relationship(row) for row in rows]

    def delete_relationship(self, relationship_id: str) -> None:
        identifier = _identifier(relationship_id, "relationship_id")
        with self._connection() as connection:
            cursor = connection.execute("DELETE FROM relationships WHERE id=?", (identifier,))
            if cursor.rowcount == 0:
                raise NotFoundError("Relationship not found.")

    @staticmethod
    def _evidence(row: sqlite3.Row) -> dict[str, Any]:
        return dict(row)

    @staticmethod
    def _evidence_review(row: sqlite3.Row) -> dict[str, Any]:
        return dict(row)

    def create_evidence(self, relationship_id: str, payload: Any) -> dict[str, Any]:
        relationship_identifier = _identifier(relationship_id, "relationship_id")
        values = validate_evidence_record(payload)
        identifier, now = str(uuid.uuid4()), utc_now()
        try:
            with self._connection() as connection:
                if connection.execute(
                    "SELECT 1 FROM relationships WHERE id=?", (relationship_identifier,)
                ).fetchone() is None:
                    raise NotFoundError("Relationship not found.")
                connection.execute(
                    "INSERT INTO evidence_records("
                    "id,relationship_id,title,evidence_type,source_name,citation,doi,url,published_year,"
                    "evidence_grade,grade_rationale,review_status,created_at"
                    ") VALUES(?,?,?,?,?,?,?,?,?,?,?,'unreviewed',?)",
                    (
                        identifier, relationship_identifier, values["title"], values["evidence_type"],
                        values.get("source_name"), values.get("citation"), values.get("doi"), values.get("url"),
                        values.get("published_year"), values["evidence_grade"], values.get("grade_rationale"), now,
                    ),
                )
                row = connection.execute(
                    "SELECT * FROM evidence_records WHERE id=?", (identifier,)
                ).fetchone()
                return self._evidence(row)
        except sqlite3.IntegrityError as exc:
            if "unique" in str(exc).lower():
                raise ConflictError("This DOI is already recorded for the relationship.") from exc
            raise ConflictError("Evidence record violates a database constraint.") from exc

    def get_evidence(self, evidence_id: str) -> dict[str, Any]:
        identifier = _identifier(evidence_id, "evidence_id")
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM evidence_records WHERE id=?", (identifier,)
            ).fetchone()
        if row is None:
            raise NotFoundError("Evidence record not found.")
        return self._evidence(row)

    def list_evidence(
        self,
        relationship_id: str,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        identifier = _identifier(relationship_id, "relationship_id")
        if not 1 <= limit <= MAX_EVIDENCE_RECORDS_PER_PAGE or offset < 0:
            raise ValidationError(
                f"'limit' must be 1-{MAX_EVIDENCE_RECORDS_PER_PAGE} and 'offset' must be non-negative."
            )
        with self._connection() as connection:
            if connection.execute(
                "SELECT 1 FROM relationships WHERE id=?", (identifier,)
            ).fetchone() is None:
                raise NotFoundError("Relationship not found.")
            rows = connection.execute(
                "SELECT * FROM evidence_records WHERE relationship_id=? ORDER BY created_at,id LIMIT ? OFFSET ?",
                (identifier, limit, offset),
            ).fetchall()
        return [self._evidence(row) for row in rows]

    def review_evidence(self, evidence_id: str, payload: Any) -> dict[str, Any]:
        identifier = _identifier(evidence_id, "evidence_id")
        values = validate_evidence_review(payload)
        review_identifier, now = str(uuid.uuid4()), utc_now()
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            current = connection.execute(
                "SELECT * FROM evidence_records WHERE id=?", (identifier,)
            ).fetchone()
            if current is None:
                raise NotFoundError("Evidence record not found.")
            previous_status = current["review_status"]
            connection.execute(
                "INSERT INTO evidence_reviews("
                "id,evidence_id,previous_status,new_status,reviewer,notes,created_at"
                ") VALUES(?,?,?,?,?,?,?)",
                (
                    review_identifier, identifier, previous_status, values["decision"],
                    values["reviewer"], values.get("notes"), now,
                ),
            )
            connection.execute(
                "UPDATE evidence_records SET review_status=?,last_reviewed_by=?,last_reviewed_at=? WHERE id=?",
                (values["decision"], values["reviewer"], now, identifier),
            )
            evidence_row = connection.execute(
                "SELECT * FROM evidence_records WHERE id=?", (identifier,)
            ).fetchone()
            review_row = connection.execute(
                "SELECT * FROM evidence_reviews WHERE id=?", (review_identifier,)
            ).fetchone()
        return {
            "evidence": self._evidence(evidence_row),
            "review": self._evidence_review(review_row),
        }

    def list_evidence_reviews(
        self,
        evidence_id: str,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        identifier = _identifier(evidence_id, "evidence_id")
        if not 1 <= limit <= MAX_EVIDENCE_RECORDS_PER_PAGE or offset < 0:
            raise ValidationError(
                f"'limit' must be 1-{MAX_EVIDENCE_RECORDS_PER_PAGE} and 'offset' must be non-negative."
            )
        with self._connection() as connection:
            if connection.execute(
                "SELECT 1 FROM evidence_records WHERE id=?", (identifier,)
            ).fetchone() is None:
                raise NotFoundError("Evidence record not found.")
            rows = connection.execute(
                "SELECT * FROM evidence_reviews WHERE evidence_id=? ORDER BY created_at,id LIMIT ? OFFSET ?",
                (identifier, limit, offset),
            ).fetchall()
        return [self._evidence_review(row) for row in rows]

    def graph(
        self,
        entity_id: str,
        *,
        depth: int = 1,
        max_nodes: int = MAX_GRAPH_NODES,
        max_relationships: int = MAX_GRAPH_RELATIONSHIPS,
    ) -> dict[str, Any]:
        root_id = _identifier(entity_id, "entity_id")
        if not 1 <= depth <= 5:
            raise ValidationError("'depth' must be between 1 and 5.")
        if not 1 <= max_nodes <= MAX_GRAPH_NODES:
            raise ValidationError(f"'max_nodes' must be between 1 and {MAX_GRAPH_NODES}.")
        if not 1 <= max_relationships <= MAX_GRAPH_RELATIONSHIPS:
            raise ValidationError(
                f"'max_relationships' must be between 1 and {MAX_GRAPH_RELATIONSHIPS}."
            )
        visited = {root_id}
        frontier = {root_id}
        edges: dict[str, dict[str, Any]] = {}
        with self._connection() as connection:
            connection.execute("BEGIN")
            root_row = connection.execute("SELECT * FROM entities WHERE id=?", (root_id,)).fetchone()
            if root_row is None:
                raise NotFoundError("Entity not found.")
            for _ in range(depth):
                if not frontier:
                    break
                ordered_frontier = sorted(frontier)
                placeholders = ",".join("?" for _ in ordered_frontier)
                rows = connection.execute(
                    f"SELECT * FROM relationships WHERE source_id IN ({placeholders}) OR target_id IN ({placeholders}) "
                    "ORDER BY id LIMIT ?",
                    (*ordered_frontier, *ordered_frontier, max_relationships + 1),
                ).fetchall()
                if len(rows) > max_relationships:
                    raise ValidationError(
                        f"Graph traversal is limited to {max_relationships} relationships."
                    )
                next_frontier: set[str] = set()
                for row in rows:
                    edge = self._relationship(row)
                    if edge["id"] not in edges and len(edges) >= max_relationships:
                        raise ValidationError(
                            f"Graph traversal is limited to {max_relationships} relationships."
                        )
                    edges[edge["id"]] = edge
                    if edge["source_id"] in frontier and edge["target_id"] not in visited:
                        neighbor = edge["target_id"]
                    elif edge["target_id"] in frontier and edge["source_id"] not in visited:
                        neighbor = edge["source_id"]
                    else:
                        continue
                    if len(visited) >= max_nodes:
                        raise ValidationError(f"Graph traversal is limited to {max_nodes} entities.")
                    visited.add(neighbor)
                    next_frontier.add(neighbor)
                frontier = next_frontier
            identifiers = sorted(visited)
            placeholders = ",".join("?" for _ in identifiers)
            entity_rows = connection.execute(
                f"SELECT * FROM entities WHERE id IN ({placeholders}) ORDER BY name COLLATE NOCASE,id", identifiers
            ).fetchall()
        return {"root_id": root_id, "depth": depth,
                "entities": [self._entity(row) for row in entity_rows],
                "relationships": sorted(edges.values(), key=lambda edge: edge["id"])}

    def stats(self) -> dict[str, Any]:
        with self._connection() as connection:
            connection.execute("BEGIN")
            entity_count = connection.execute("SELECT COUNT(*) FROM entities").fetchone()[0]
            relationship_count = connection.execute("SELECT COUNT(*) FROM relationships").fetchone()[0]
            evidence_count = connection.execute("SELECT COUNT(*) FROM evidence_records").fetchone()[0]
            evidence_review_count = connection.execute("SELECT COUNT(*) FROM evidence_reviews").fetchone()[0]
            kind_rows = connection.execute(
                "SELECT kind, COUNT(*) AS count FROM entities GROUP BY kind ORDER BY kind"
            ).fetchall()
            evidence_status_rows = connection.execute(
                "SELECT review_status, COUNT(*) AS count FROM evidence_records GROUP BY review_status ORDER BY review_status"
            ).fetchall()
        return {
            "entity_count": entity_count,
            "relationship_count": relationship_count,
            "evidence_count": evidence_count,
            "evidence_review_count": evidence_review_count,
            "entities_by_kind": {row["kind"]: row["count"] for row in kind_rows},
            "evidence_by_review_status": {
                row["review_status"]: row["count"] for row in evidence_status_rows
            },
        }

    def export_data(self) -> dict[str, Any]:
        # All graph and provenance tables are read from one consistent SQLite snapshot.
        with self._connection() as connection:
            connection.execute("BEGIN")
            entity_rows = connection.execute(
                "SELECT * FROM entities ORDER BY name COLLATE NOCASE, id"
            ).fetchall()
            relationship_rows = connection.execute(
                "SELECT * FROM relationships ORDER BY created_at, id"
            ).fetchall()
            evidence_rows = connection.execute(
                "SELECT * FROM evidence_records ORDER BY created_at, id"
            ).fetchall()
            review_rows = connection.execute(
                "SELECT * FROM evidence_reviews ORDER BY created_at, id"
            ).fetchall()
        return {
            "schema_version": SCHEMA_VERSION,
            "exported_at": utc_now(),
            "entities": [self._entity(row) for row in entity_rows],
            "relationships": [self._relationship(row) for row in relationship_rows],
            "evidence_records": [self._evidence(row) for row in evidence_rows],
            "evidence_reviews": [self._evidence_review(row) for row in review_rows],
        }
