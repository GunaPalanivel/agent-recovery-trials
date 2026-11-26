import json
import sqlite3
import tempfile
import threading
from contextlib import closing
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from src.tool_service import make_server


class ToolServiceTests(unittest.TestCase):
    def start(self, mode="healthy", enforce_keys=True):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / "effects.sqlite"
        server = make_server(self.db, mode=mode, enforce_keys=enforce_keys)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}/effects"

    def request(self, operation="order-1", amount=7, key="key-1", read=False, extra=None):
        if read:
            req = Request(self.url + "?operation_id=" + operation)
        else:
            body = {"operation_id": operation, "amount": amount}
            body.update(extra or {})
            req = Request(self.url, json.dumps(body).encode(),
                          {"Content-Type": "application/json", "Idempotency-Key": key})
        try:
            response = urlopen(req, timeout=3)
        except HTTPError as error:
            response = error
        with response:
            return response.status, json.load(response)

    def rows(self, table):
        with closing(sqlite3.connect(self.db)) as db:
            return db.execute(f"SELECT * FROM {table}").fetchall()

    def test_healthy_persists_and_readback_is_safe(self):
        self.start()
        self.assertEqual(self.request()[0], 201)
        status, result = self.request(read=True)
        self.assertEqual(status, 200)
        self.assertEqual(len(result["effects"]), 1)
        self.assertEqual(len(self.rows("effects")), 1)
        self.assertEqual(len(self.rows("request_log")), 2)
        with closing(sqlite3.connect(self.db)) as db:
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("DELETE FROM request_log")

    def test_after_commit_same_key_once_fresh_key_duplicates(self):
        self.start("after-commit")
        self.assertEqual(self.request()[0], 504)
        self.assertEqual(len(self.rows("effects")), 1)
        self.assertEqual(self.request()[0], 200)
        self.assertEqual(len(self.rows("effects")), 1)
        self.assertEqual(self.request(key="key-2")[0], 201)
        self.assertEqual(len(self.rows("effects")), 2)

    def test_backend_without_keys_duplicates_same_key(self):
        self.start("after-commit", enforce_keys=False)
        self.assertEqual(self.request()[0], 504)
        self.assertEqual(self.request()[0], 201)
        self.assertEqual(len(self.rows("effects")), 2)

    def test_before_commit_first_attempt_has_no_effect_then_retry_commits(self):
        self.start("before-commit")
        self.assertEqual(self.request()[0], 504)
        self.assertEqual(self.rows("effects"), [])
        self.assertEqual(self.request(read=True)[1]["effects"], [])
        self.assertEqual(self.request()[0], 201)
        self.assertEqual(len(self.rows("effects")), 1)

    def test_unreadable_result_commits_but_readback_unavailable(self):
        self.start("unreadable-result")
        self.assertEqual(self.request()[0], 504)
        self.assertEqual(self.request(read=True)[0], 503)
        self.assertEqual(len(self.rows("effects")), 1)

    def test_payload_cannot_select_fault_and_key_conflict_rejected(self):
        self.start()
        self.assertEqual(self.request(extra={"fault": "after-commit"})[0], 400)
        self.assertEqual(self.request()[0], 201)
        self.assertEqual(self.request(amount=8)[0], 409)
        self.assertEqual(len(self.rows("effects")), 1)

    def test_concurrent_same_key_injects_once_and_commits_once(self):
        self.start("after-commit")
        with ThreadPoolExecutor(max_workers=4) as pool:
            statuses = list(pool.map(lambda _: self.request()[0], range(4)))
        self.assertEqual(sorted(statuses), [200, 200, 200, 504])
        self.assertEqual(len(self.rows("effects")), 1)
        self.assertEqual(len(self.rows("request_log")), 4)

    def test_invalid_amounts_do_not_consume_injection(self):
        self.start("before-commit")
        for amount in (True, 0, -1, 1.5, "7", 10**13):
            with self.subTest(amount=amount):
                self.assertEqual(self.request(amount=amount)[0], 400)
        self.assertEqual(self.request()[0], 504)
        self.assertEqual(self.rows("effects"), [])


if __name__ == "__main__":
    unittest.main()
