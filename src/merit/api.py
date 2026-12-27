"""Small, dependency-free JSON HTTP API for the MERIT knowledge graph."""
from __future__ import annotations

import hmac
import ipaddress
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlsplit

from . import __version__
from .insights import build_insights, find_shortest_path
from .store import ConflictError, GraphStore, NotFoundError, ValidationError

DEFAULT_MAX_BODY_BYTES = 1_048_576
MAX_QUERY_FIELDS = 50
REQUEST_TIMEOUT_SECONDS = 30


class MERITHTTPServer(ThreadingHTTPServer):
    """Threaded HTTP server with a finite client request timeout."""

    daemon_threads = True

    def get_request(self):
        request, client_address = super().get_request()
        request.settimeout(REQUEST_TIMEOUT_SECONDS)
        return request, client_address


def _positive_int(value: str | None, field: str, default: int) -> int:
    if value is None:
        return default
    try:
        result = int(value)
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"'{field}' must be an integer.") from exc
    if result < 0:
        raise ValidationError(f"'{field}' must be non-negative.")
    return result


def _is_loopback_host(host: str) -> bool:
    normalized = host.strip().lower().rstrip(".")
    if normalized == "localhost":
        return True
    try:
        return ipaddress.ip_address(normalized).is_loopback
    except ValueError:
        return False


def make_handler(store: GraphStore, *, api_key: str | None = None,
                 max_body_bytes: int = DEFAULT_MAX_BODY_BYTES):
    """Create an isolated request handler bound to a store and optional API key."""
    class MERITRequestHandler(BaseHTTPRequestHandler):
        server_version = "MERIT/1.3"
        sys_version = ""

        def log_message(self, format: str, *args: Any) -> None:
            # Request URLs may contain sensitive search terms; access logs are disabled by default.
            return

        def _send(self, status: int, payload: dict[str, Any]) -> None:
            body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'none'")
            if self.close_connection:
                self.send_header("Connection", "close")
            if status == 401:
                self.send_header("WWW-Authenticate", 'Bearer realm="MERIT"')
            self.end_headers()
            self.wfile.write(body)

        def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:
            # BaseHTTPRequestHandler otherwise emits an HTML 501 response for unknown methods.
            status = 405 if code == 501 else code
            self.close_connection = True
            error = "Method not allowed." if status == 405 else "Invalid HTTP request."
            try:
                self._send(status, {"error": error, "status": status})
            except (BrokenPipeError, ConnectionResetError):
                return

        def _body(self) -> dict[str, Any]:
            content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
            if content_type != "application/json":
                self.close_connection = True
                self._send(415, {"error": "Content-Type must be application/json.", "status": 415})
                raise _ResponseSent
            raw_length = self.headers.get("Content-Length")
            if raw_length is None:
                self.close_connection = True
                raise ValidationError("Content-Length header is required.")
            try:
                length = int(raw_length)
            except ValueError as exc:
                self.close_connection = True
                raise ValidationError("Content-Length must be an integer.") from exc
            if length < 0:
                self.close_connection = True
                raise ValidationError("Content-Length must be non-negative.")
            if length > max_body_bytes:
                self.close_connection = True
                self._send(413, {"error": "Request body is too large.", "status": 413})
                raise _ResponseSent
            raw = self.rfile.read(length)
            if len(raw) != length:
                self.close_connection = True
                raise ValidationError("Request body length does not match Content-Length.")
            try:
                value = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ValidationError("Request body must be valid UTF-8 JSON.") from exc
            if not isinstance(value, dict):
                raise ValidationError("Request body must be a JSON object.")
            return value

        def _authorized(self, path: str) -> bool:
            if not api_key or path == "/health":
                return True
            supplied = self.headers.get("Authorization", "")
            prefix = "Bearer "
            if not supplied.startswith(prefix):
                return False
            return hmac.compare_digest(supplied[len(prefix):], api_key)

        def _dispatch(self, method: str) -> None:
            parsed = urlsplit(self.path)
            path = parsed.path.rstrip("/") or "/"
            if not self._authorized(path):
                self.close_connection = True
                self._send(401, {"error": "Authentication required.", "status": 401})
                return
            try:
                try:
                    query = parse_qs(parsed.query, keep_blank_values=False, max_num_fields=MAX_QUERY_FIELDS)
                except ValueError as exc:
                    raise ValidationError(f"Query string exceeds the {MAX_QUERY_FIELDS}-field limit.") from exc

                if path == "/health" and method == "GET":
                    try:
                        database = store.health()
                    except Exception:
                        self._send(503, {"error": "Service is not ready.", "status": 503})
                        return
                    self._send(200, {
                        "status": "ok",
                        "service": "MERIT",
                        "version": __version__,
                        "database": database,
                    })
                    return
                if path == "/api/v1/stats" and method == "GET":
                    self._send(200, store.stats())
                    return
                if path == "/api/v1/entities":
                    if method == "GET":
                        limit = _positive_int(query.get("limit", [None])[0], "limit", 50)
                        offset = _positive_int(query.get("offset", [None])[0], "offset", 0)
                        items = store.list_entities(kind=query.get("kind", [None])[0],
                                                    query=query.get("q", [None])[0],
                                                    limit=limit, offset=offset)
                        self._send(200, {"items": items, "limit": limit, "offset": offset})
                        return
                    if method == "POST":
                        self._send(201, {"item": store.create_entity(self._body())})
                        return
                if path.startswith("/api/v1/entities/"):
                    entity_id = path.removeprefix("/api/v1/entities/")
                    if "/" not in entity_id and entity_id:
                        if method == "GET":
                            self._send(200, {"item": store.get_entity(entity_id)})
                            return
                        if method == "PATCH":
                            self._send(200, {"item": store.update_entity(entity_id, self._body())})
                            return
                        if method == "DELETE":
                            store.delete_entity(entity_id)
                            self._send(200, {"deleted": True})
                            return
                if path == "/api/v1/relationships":
                    if method == "GET":
                        limit = _positive_int(query.get("limit", [None])[0], "limit", 100)
                        offset = _positive_int(query.get("offset", [None])[0], "offset", 0)
                        items = store.list_relationships(
                            entity_id=query.get("entity_id", [None])[0],
                            relation_type=query.get("type", [None])[0],
                            limit=limit,
                            offset=offset,
                        )
                        self._send(200, {"items": items, "limit": limit, "offset": offset})
                        return
                    if method == "POST":
                        self._send(201, {"item": store.create_relationship(self._body())})
                        return
                if path.startswith("/api/v1/relationships/") and path.endswith("/evidence"):
                    relationship_id = path.removeprefix("/api/v1/relationships/").removesuffix("/evidence")
                    if relationship_id and "/" not in relationship_id:
                        if method == "GET":
                            limit = _positive_int(query.get("limit", [None])[0], "limit", 100)
                            offset = _positive_int(query.get("offset", [None])[0], "offset", 0)
                            items = store.list_evidence(relationship_id, limit=limit, offset=offset)
                            self._send(200, {"items": items, "limit": limit, "offset": offset})
                            return
                        if method == "POST":
                            self._send(201, {"item": store.create_evidence(relationship_id, self._body())})
                            return
                if path.startswith("/api/v1/evidence/"):
                    evidence_path = path.removeprefix("/api/v1/evidence/")
                    if evidence_path.endswith("/reviews"):
                        evidence_id = evidence_path.removesuffix("/reviews")
                        if evidence_id and "/" not in evidence_id:
                            if method == "GET":
                                limit = _positive_int(query.get("limit", [None])[0], "limit", 100)
                                offset = _positive_int(query.get("offset", [None])[0], "offset", 0)
                                items = store.list_evidence_reviews(evidence_id, limit=limit, offset=offset)
                                self._send(200, {"items": items, "limit": limit, "offset": offset})
                                return
                            if method == "POST":
                                result = store.review_evidence(evidence_id, self._body())
                                self._send(201, result)
                                return
                    elif evidence_path and "/" not in evidence_path and method == "GET":
                        self._send(200, {"item": store.get_evidence(evidence_path)})
                        return
                if path.startswith("/api/v1/relationships/") and method == "DELETE":
                    relationship_id = path.removeprefix("/api/v1/relationships/")
                    if relationship_id and "/" not in relationship_id:
                        store.delete_relationship(relationship_id)
                        self._send(200, {"deleted": True})
                        return
                if path == "/api/v1/graph" and method == "GET":
                    entity_id = query.get("entity_id", [None])[0]
                    if not entity_id:
                        raise ValidationError("'entity_id' query parameter is required.")
                    depth = _positive_int(query.get("depth", [None])[0], "depth", 1)
                    self._send(200, store.graph(entity_id, depth=depth))
                    return
                if path == "/api/v1/insights" and method == "GET":
                    self._send(200, build_insights(store.export_data()))
                    return
                if path == "/api/v1/paths" and method == "GET":
                    source_id = query.get("source_id", [None])[0]
                    target_id = query.get("target_id", [None])[0]
                    if not source_id or not target_id:
                        raise ValidationError("'source_id' and 'target_id' query parameters are required.")
                    max_depth = _positive_int(query.get("max_depth", [None])[0], "max_depth", 5)
                    direction = query.get("direction", ["both"])[0]
                    result = find_shortest_path(
                        store.export_data(), source_id, target_id, max_depth=max_depth, direction=direction
                    )
                    self._send(200, result)
                    return
                if path == "/api/v1/export" and method == "GET":
                    self._send(200, store.export_data())
                    return
                self.close_connection = True
                self._send(404, {"error": "Route not found.", "status": 404})
            except _ResponseSent:
                return
            except ValidationError as exc:
                self._send(422, {"error": str(exc), "status": 422})
            except NotFoundError as exc:
                self._send(404, {"error": str(exc), "status": 404})
            except ConflictError as exc:
                self._send(409, {"error": str(exc), "status": 409})
            except (BrokenPipeError, ConnectionResetError):
                return
            except Exception:
                # Keep internal exception details out of the public response.
                try:
                    self._send(500, {"error": "An internal server error occurred.", "status": 500})
                except (BrokenPipeError, ConnectionResetError):
                    return

        def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler protocol
            self._dispatch("GET")

        def do_POST(self) -> None:  # noqa: N802
            self._dispatch("POST")

        def do_PATCH(self) -> None:  # noqa: N802
            self._dispatch("PATCH")

        def do_DELETE(self) -> None:  # noqa: N802
            self._dispatch("DELETE")

    return MERITRequestHandler


class _ResponseSent(Exception):
    """Internal control flow after a response has already been written."""


def create_server(host: str, port: int, store: GraphStore, *, api_key: str | None = None,
                  max_body_bytes: int = DEFAULT_MAX_BODY_BYTES) -> ThreadingHTTPServer:
    if api_key is not None and (
        not isinstance(api_key, str) or len(api_key) < 32 or not api_key.strip()
    ):
        raise ValueError("MERIT_API_KEY must be a non-empty string of at least 32 characters when configured.")
    if not 0 <= port <= 65535:
        raise ValueError("MERIT_PORT must be between 0 and 65535.")
    if not 1 <= max_body_bytes <= 10_485_760:
        raise ValueError("Maximum request body size must be between 1 byte and 10 MiB.")
    if not _is_loopback_host(host) and not api_key:
        raise ValueError("MERIT_API_KEY is required when MERIT_HOST is not a loopback address.")
    return MERITHTTPServer((host, port), make_handler(store, api_key=api_key, max_body_bytes=max_body_bytes))


def serve() -> None:
    host = os.getenv("MERIT_HOST", "127.0.0.1")
    try:
        port = int(os.getenv("MERIT_PORT", "8000"))
        max_body_bytes = int(os.getenv("MERIT_MAX_BODY_BYTES", str(DEFAULT_MAX_BODY_BYTES)))
    except ValueError as exc:
        raise SystemExit("MERIT_PORT and MERIT_MAX_BODY_BYTES must be integers.") from exc
    database_path = os.getenv("MERIT_DB_PATH", "data/merit.db")
    api_key = os.getenv("MERIT_API_KEY") or None
    store = GraphStore(database_path)
    try:
        server = create_server(host, port, store, api_key=api_key, max_body_bytes=max_body_bytes)
    except Exception:
        store.close()
        raise
    print(f"MERIT API listening on http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down MERIT API.")
    finally:
        server.server_close()
        store.close()
