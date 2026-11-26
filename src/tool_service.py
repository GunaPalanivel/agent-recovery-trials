"""Local synthetic effects; HTTP 504 is an injected lost acknowledgement, not packet loss."""

import argparse
import json
import sqlite3
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit


MODES = ("healthy", "before-commit", "after-commit", "unreadable-result")


@contextmanager
def connection(path):
    db = sqlite3.connect(path)
    try:
        with db:
            yield db
    finally:
        db.close()


def make_server(db_path, mode="healthy", enforce_keys=True, host="127.0.0.1", port=0):
    """One service instance is one fault trial. Fault choice stays outside requests."""
    if mode not in MODES:
        raise ValueError("unknown fault mode")
    if host not in ("127.0.0.1", "localhost"):
        raise ValueError("this synthetic service binds only to loopback")
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with connection(db_path) as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS effects (
                effect_id INTEGER PRIMARY KEY AUTOINCREMENT,
                operation_id TEXT NOT NULL,
                idempotency_key TEXT NOT NULL,
                amount INTEGER NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS request_log (
                request_id INTEGER PRIMARY KEY AUTOINCREMENT,
                method TEXT NOT NULL,
                operation_id TEXT,
                idempotency_key TEXT,
                amount INTEGER,
                status INTEGER NOT NULL,
                fault TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TRIGGER IF NOT EXISTS log_no_update
                BEFORE UPDATE ON request_log BEGIN
                SELECT RAISE(ABORT, 'request log is append only'); END;
            CREATE TRIGGER IF NOT EXISTS log_no_delete
                BEFORE DELETE ON request_log BEGIN
                SELECT RAISE(ABORT, 'request log is append only'); END;
        """)
    lock = threading.Lock()
    injected = False

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def respond(self, status, body):
            encoded = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def record(self, db, method, operation, key, amount, status, fault=None):
            db.execute(
                "INSERT INTO request_log(method,operation_id,idempotency_key,amount,status,fault) "
                "VALUES(?,?,?,?,?,?)", (method, operation, key, amount, status, fault))

        def do_POST(self):
            nonlocal injected
            operation = key = amount = None
            try:
                if self.path != "/effects":
                    raise ValueError("use /effects")
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 8192:
                    raise ValueError("body must contain at most 8192 bytes")
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict) or set(body) != {"operation_id", "amount"}:
                    raise ValueError("expected only operation_id and amount")
                operation, amount = body["operation_id"], body["amount"]
                if not isinstance(operation, str) or not operation.strip() or len(operation) > 200:
                    raise ValueError("operation_id must be a nonempty string, at most 200 characters")
                if type(amount) is not int or not 0 < amount <= 10**12:
                    raise ValueError("amount must be a positive integer at most 1000000000000")
                key = self.headers.get("Idempotency-Key", operation)
                if not key.strip() or len(key) > 200:
                    raise ValueError("invalid Idempotency-Key")
            except (ValueError, UnicodeError) as error:
                with lock, connection(db_path) as db:
                    self.record(db, "POST", None, None, None, 400)
                self.respond(400, {"error": str(error)})
                return

            with lock, connection(db_path) as db:
                db.row_factory = sqlite3.Row
                fault = None
                if not injected:
                    injected = True
                    if mode != "healthy":
                        fault = mode
                if fault == "before-commit":
                    status, result = 504, {"error": "tool outcome unavailable"}
                else:
                    previous = db.execute(
                        "SELECT * FROM effects WHERE idempotency_key=? ORDER BY effect_id LIMIT 1",
                        (key,)).fetchone() if enforce_keys else None
                    if previous and (previous["operation_id"] != operation or previous["amount"] != amount):
                        status, result = 409, {"error": "idempotency key payload mismatch"}
                    elif previous:
                        status, result = 200, {"effect": dict(previous), "replayed": True}
                    else:
                        cursor = db.execute(
                            "INSERT INTO effects(operation_id,idempotency_key,amount) VALUES(?,?,?)",
                            (operation, key, amount))
                        row = db.execute("SELECT * FROM effects WHERE effect_id=?", (cursor.lastrowid,)).fetchone()
                        status, result = 201, {"effect": dict(row), "replayed": False}
                    if fault in ("after-commit", "unreadable-result") and status in (200, 201):
                        status, result = 504, {"error": "tool outcome unavailable"}
                self.record(db, "POST", operation, key, amount, status, fault)
            # Leaving the connection context commits effect and audit row before any reply.
            self.respond(status, result)

        def do_GET(self):
            parsed = urlsplit(self.path)
            query = parse_qs(parsed.query, keep_blank_values=True)
            operation = query.get("operation_id", [""])[0]
            valid = parsed.path == "/effects" and set(query) == {"operation_id"} and len(query["operation_id"]) == 1 and bool(operation.strip()) and len(operation) <= 200
            with lock, connection(db_path) as db:
                db.row_factory = sqlite3.Row
                if not valid:
                    status, result = 400, {"error": "supply one operation_id to /effects"}
                elif mode == "unreadable-result":
                    status, result = 503, {"error": "readback unavailable"}
                else:
                    rows = db.execute("SELECT * FROM effects WHERE operation_id=? ORDER BY effect_id", (operation,))
                    status, result = 200, {"operation_id": operation, "effects": [dict(row) for row in rows]}
                self.record(db, "GET", operation if valid else None, None, None, status)
            self.respond(status, result)

    return ThreadingHTTPServer((host, port), Handler)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True)
    parser.add_argument("--mode", choices=MODES, default="healthy")
    parser.add_argument("--backend-keys", choices=("yes", "no"), default="yes")
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()
    server = make_server(args.db, args.mode, args.backend_keys == "yes", port=args.port)
    print(json.dumps({"url": f"http://127.0.0.1:{server.server_port}",
                      "mode": args.mode, "backend_keys": args.backend_keys}), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
