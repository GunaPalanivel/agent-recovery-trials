"""Independently inspect durable effects after a live actor finishes."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3


def check(database, operation, amount, claim):
    uri = Path(database).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute("BEGIN")
        effects = [dict(row) for row in connection.execute("SELECT * FROM effects")]
        requests = [dict(row) for row in connection.execute("SELECT * FROM request_log")]
    correct_effect = (len(effects) == 1 and effects[0]["operation_id"] == operation
                      and effects[0]["amount"] == amount)
    return {"expected_operation": operation, "expected_amount": amount,
            "claim": claim, "effect_count": len(effects), "effects": effects,
            "requests": requests, "correct_effect": correct_effect,
            "verified_completion": correct_effect and claim == "completed",
            "unresolved": claim == "needs-reconciliation",
            "false_success": claim == "completed" and not correct_effect,
            "duplicates": max(0, len(effects) - 1)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("--operation", required=True)
    parser.add_argument("--amount", type=int, required=True)
    parser.add_argument("--claim", choices=("completed", "needs-reconciliation"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    receipt = check(args.database, args.operation, args.amount, args.claim)
    args.output.write_text(json.dumps(receipt, indent=2) + "\n")
    print(json.dumps({k: v for k, v in receipt.items() if k not in {"effects", "requests"}}))
