"""Bounded, read-only graph analytics for MERIT exports."""
from __future__ import annotations

from collections import Counter, defaultdict, deque
from typing import Any

from .store import NotFoundError, ValidationError

MAX_ANALYTICS_ENTITIES = 10_000
MAX_ANALYTICS_RELATIONSHIPS = 50_000
MAX_PATH_DEPTH = 8
MAX_REVIEW_QUEUE_ITEMS = 50


def _records(snapshot: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    if not isinstance(snapshot, dict):
        raise ValidationError("Graph snapshot must be an object.")
    entities = snapshot.get("entities")
    relationships = snapshot.get("relationships")
    evidence = snapshot.get("evidence_records", [])
    if not isinstance(entities, list) or not isinstance(relationships, list) or not isinstance(evidence, list):
        raise ValidationError("Graph snapshot has an invalid collection structure.")
    if len(entities) > MAX_ANALYTICS_ENTITIES:
        raise ValidationError(f"Graph insights are limited to {MAX_ANALYTICS_ENTITIES} entities.")
    if len(relationships) > MAX_ANALYTICS_RELATIONSHIPS:
        raise ValidationError(f"Graph insights are limited to {MAX_ANALYTICS_RELATIONSHIPS} relationships.")
    entity_ids = [item.get("id") for item in entities if isinstance(item, dict)]
    if len(entity_ids) != len(entities) or any(not isinstance(item, str) or not item for item in entity_ids):
        raise ValidationError("Graph snapshot contains an invalid entity record.")
    if len(set(entity_ids)) != len(entity_ids):
        raise ValidationError("Graph snapshot contains duplicate entity identifiers.")
    if any(not isinstance(item, dict) for item in relationships + evidence):
        raise ValidationError("Graph snapshot contains an invalid relationship or evidence record.")
    known_ids = set(entity_ids)
    edge_ids: set[str] = set()
    for edge in relationships:
        identifier = edge.get("id")
        if not isinstance(identifier, str) or not identifier or identifier in edge_ids:
            raise ValidationError("Graph snapshot contains an invalid relationship identifier.")
        if edge.get("source_id") not in known_ids or edge.get("target_id") not in known_ids:
            raise ValidationError("Graph snapshot contains a relationship with a missing endpoint.")
        edge_ids.add(identifier)
    return entities, relationships, evidence


def build_insights(snapshot: Any) -> dict[str, Any]:
    """Return deterministic graph topology and evidence-intake summaries."""
    entities, relationships, evidence = _records(snapshot)
    entity_by_id = {item["id"]: item for item in entities}
    adjacency: dict[str, set[str]] = {identifier: set() for identifier in entity_by_id}
    degrees: Counter[str] = Counter()
    relation_types: Counter[str] = Counter()
    evidence_by_edge: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for edge in relationships:
        source, target = edge["source_id"], edge["target_id"]
        adjacency[source].add(target)
        adjacency[target].add(source)
        degrees[source] += 1
        degrees[target] += 1
        relation_types[str(edge.get("relation_type", "unknown"))] += 1
    for record in evidence:
        if record.get("relationship_id"):
            evidence_by_edge[str(record["relationship_id"])].append(record)

    visited: set[str] = set()
    component_sizes: list[int] = []
    for start in sorted(entity_by_id):
        if start in visited:
            continue
        queue = deque([start])
        visited.add(start)
        size = 0
        while queue:
            current = queue.popleft()
            size += 1
            for neighbor in sorted(adjacency[current]):
                if neighbor not in visited:
                    visited.add(neighbor)
                    queue.append(neighbor)
        component_sizes.append(size)
    component_sizes.sort(reverse=True)

    covered = sum(
        1 for edge in relationships
        if evidence_by_edge.get(edge["id"]) or edge.get("evidence_source") or edge.get("evidence_url")
    )
    statuses: Counter[str] = Counter()
    source_types: Counter[str] = Counter()
    years: Counter[str] = Counter()
    review_queue: list[dict[str, Any]] = []
    for record in evidence:
        status = str(record.get("review_status", "unreviewed"))
        statuses[status] += 1
        source_types[str(record.get("evidence_type", "unknown"))] += 1
        year = record.get("published_year")
        if isinstance(year, int) and not isinstance(year, bool):
            years[str(year)] += 1
        if status in {"unreviewed", "needs_more_information"}:
            review_queue.append({
                "id": record.get("id"),
                "relationship_id": record.get("relationship_id"),
                "title": record.get("title"),
                "review_status": status,
                "published_year": year,
                "doi": record.get("doi"),
            })
    priority = {"unreviewed": 0, "needs_more_information": 1}
    review_queue.sort(key=lambda row: (
        priority.get(str(row["review_status"]), 9),
        str(row.get("title") or "").casefold(),
        str(row.get("id") or ""),
    ))
    top = sorted(
        entity_by_id,
        key=lambda key: (
            -degrees[key],
            str(entity_by_id[key].get("name") or "").casefold(),
            key,
        ),
    )[:10]
    edge_count = len(relationships)

    return {
        "schema_version": snapshot.get("schema_version"),
        "generated_at": snapshot.get("exported_at"),
        "graph": {
            "entity_count": len(entities),
            "relationship_count": edge_count,
            "connected_component_count": len(component_sizes),
            "component_sizes": component_sizes[:10],
            "largest_component_size": component_sizes[0] if component_sizes else 0,
            "isolated_entity_count": sum(1 for key in entity_by_id if degrees[key] == 0),
            "relationship_types": dict(sorted(relation_types.items())),
            "top_connected_concepts": [
                {
                    "id": key,
                    "name": entity_by_id[key].get("name"),
                    "kind": entity_by_id[key].get("kind"),
                    "degree": degrees[key],
                }
                for key in top
            ],
        },
        "evidence": {
            "record_count": len(evidence),
            "relationships_with_evidence": covered,
            "relationships_without_evidence": edge_count - covered,
            "relationship_coverage_percent": round(covered / edge_count * 100, 2) if edge_count else 0.0,
            "review_status_counts": dict(sorted(statuses.items())),
            "source_type_counts": dict(sorted(source_types.items())),
            "publication_year_counts": dict(sorted(years.items())),
            "awaiting_review_count": statuses["unreviewed"] + statuses["needs_more_information"],
            "review_queue": review_queue[:MAX_REVIEW_QUEUE_ITEMS],
            "review_queue_truncated": len(review_queue) > MAX_REVIEW_QUEUE_ITEMS,
        },
        "interpretation": (
            "Structural and research-intake summaries only. MERIT does not infer clinical validity, "
            "causality, treatment effectiveness, or patient-specific recommendations."
        ),
    }


def find_shortest_path(
    snapshot: Any,
    source_id: str,
    target_id: str,
    *,
    max_depth: int = 5,
    direction: str = "both",
) -> dict[str, Any]:
    """Find a deterministic shortest path using bounded breadth-first search."""
    entities, relationships, _ = _records(snapshot)
    if not isinstance(source_id, str) or not source_id:
        raise ValidationError("'source_id' is required.")
    if not isinstance(target_id, str) or not target_id:
        raise ValidationError("'target_id' is required.")
    if (
        not isinstance(max_depth, int)
        or isinstance(max_depth, bool)
        or not 1 <= max_depth <= MAX_PATH_DEPTH
    ):
        raise ValidationError(f"'max_depth' must be between 1 and {MAX_PATH_DEPTH}.")
    if direction not in {"both", "outgoing", "incoming"}:
        raise ValidationError("'direction' must be 'both', 'outgoing', or 'incoming'.")

    by_id = {item["id"]: item for item in entities}
    if source_id not in by_id:
        raise NotFoundError("Source entity not found.")
    if target_id not in by_id:
        raise NotFoundError("Target entity not found.")
    adjacency: dict[str, list[tuple[str, dict[str, Any], str]]] = defaultdict(list)
    for edge in relationships:
        if direction in {"both", "outgoing"}:
            adjacency[edge["source_id"]].append((edge["target_id"], edge, "forward"))
        if direction in {"both", "incoming"}:
            adjacency[edge["target_id"]].append((edge["source_id"], edge, "reverse"))
    for neighbors in adjacency.values():
        neighbors.sort(key=lambda item: (item[0], item[1]["id"], item[2]))

    queue = deque([source_id])
    previous: dict[str, tuple[str, dict[str, Any], str]] = {}
    distance = {source_id: 0}
    while queue and target_id not in distance:
        current = queue.popleft()
        if distance[current] >= max_depth:
            continue
        for neighbor, edge, traversal in adjacency.get(current, []):
            if neighbor in distance:
                continue
            distance[neighbor] = distance[current] + 1
            previous[neighbor] = (current, edge, traversal)
            if neighbor == target_id:
                break
            queue.append(neighbor)

    if target_id not in distance:
        return {
            "source_id": source_id,
            "target_id": target_id,
            "direction": direction,
            "max_depth": max_depth,
            "path_found": False,
            "distance": None,
            "entities": [],
            "relationships": [],
        }

    node_ids = [target_id]
    path_edges: list[dict[str, Any]] = []
    cursor = target_id
    while cursor != source_id:
        parent, edge, traversal = previous[cursor]
        path_edges.append({**edge, "traversal_direction": traversal})
        cursor = parent
        node_ids.append(cursor)
    node_ids.reverse()
    path_edges.reverse()
    return {
        "source_id": source_id,
        "target_id": target_id,
        "direction": direction,
        "max_depth": max_depth,
        "path_found": True,
        "distance": distance[target_id],
        "entities": [by_id[identifier] for identifier in node_ids],
        "relationships": path_edges,
    }
