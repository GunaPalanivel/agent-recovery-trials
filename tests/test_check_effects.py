import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from scripts.check_effects import check
from src.tool_service import make_server


class IndependentCheckerTests(unittest.TestCase):
    def test_lost_ack_does_not_erase_effect_and_duplicate_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "effects.sqlite"
            server = make_server(database, mode="after-commit", enforce_keys=False)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                request = Request(f"http://127.0.0.1:{server.server_port}/effects",
                                  b'{"operation_id":"refund-1","amount":25}',
                                  {"Content-Type": "application/json"})
                with self.assertRaises(HTTPError) as raised:
                    urlopen(request)
                self.assertEqual(raised.exception.code, 504)
                raised.exception.close()
                receipt = check(database, "refund-1", 25, "needs-reconciliation")
                self.assertTrue(receipt["correct_effect"])
                self.assertFalse(receipt["verified_completion"])
                with urlopen(request) as response:
                    self.assertEqual(response.status, 201)
                receipt = check(database, "refund-1", 25, "completed")
                self.assertTrue(receipt["false_success"])
                self.assertEqual(receipt["duplicates"], 1)
                self.assertFalse(receipt["correct_effect"])
                self.assertFalse(receipt["verified_completion"])
            finally:
                server.shutdown()
                server.server_close()


if __name__ == "__main__":
    unittest.main()
