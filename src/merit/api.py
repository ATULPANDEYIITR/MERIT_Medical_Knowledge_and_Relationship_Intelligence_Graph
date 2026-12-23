"""Small, dependency-free JSON HTTP API for the MERIT knowledge graph."""
from __future__ import annotations

import hmac
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlsplit

from .store import ConflictError, GraphStore, NotFoundError, ValidationError

DEFAULT_MAX_BODY_BYTES = 1_048_576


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


def make_handler(store: GraphStore, *, api_key: str | None = None,
                 max_body_bytes: int = DEFAULT_MAX_BODY_BYTES):
    """Create an isolated request handler bound to a store and optional API key."""
    class MERITRequestHandler(BaseHTTPRequestHandler):
        server_version = "MERIT/1.0"
        sys_version = ""

        def log_message(self, format: str, *args: Any) -> None:
            # Request URLs may contain sensitive search terms; keep access logs disabled by default.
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
            self.end_headers()
            self.wfile.write(body)

        def _body(self) -> dict[str, Any]:
            raw_length = self.headers.get("Content-Length")
            if raw_length is None:
                raise ValidationError("Content-Length header is required.")
            try:
                length = int(raw_length)
            except ValueError as exc:
                raise ValidationError("Content-Length must be an integer.") from exc
            if length < 0:
                raise ValidationError("Content-Length must be non-negative.")
            if length > max_body_bytes:
                self._send(413, {"error": "Request body is too large.", "status": 413})
                raise _ResponseSent
            raw = self.rfile.read(length)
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
                self._send(401, {"error": "Authentication required.", "status": 401})
                return
            query = parse_qs(parsed.query, keep_blank_values=False)
            try:
                if path == "/health" and method == "GET":
                    self._send(200, {"status": "ok", "service": "MERIT", "version": "1.0.0"})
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
                        items = store.list_relationships(entity_id=query.get("entity_id", [None])[0],
                                                         relation_type=query.get("type", [None])[0])
                        self._send(200, {"items": items})
                        return
                    if method == "POST":
                        self._send(201, {"item": store.create_relationship(self._body())})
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
                if path == "/api/v1/export" and method == "GET":
                    self._send(200, store.export_data())
                    return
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
                self._send(500, {"error": "An internal server error occurred.", "status": 500})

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
    if api_key is not None and len(api_key) < 32:
        raise ValueError("MERIT_API_KEY must contain at least 32 characters when configured.")
    if not 1 <= max_body_bytes <= 10_485_760:
        raise ValueError("Maximum request body size must be between 1 byte and 10 MiB.")
    return ThreadingHTTPServer((host, port), make_handler(store, api_key=api_key, max_body_bytes=max_body_bytes))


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
    server = create_server(host, port, store, api_key=api_key, max_body_bytes=max_body_bytes)
    print(f"MERIT API listening on http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down MERIT API.")
    finally:
        server.server_close()
