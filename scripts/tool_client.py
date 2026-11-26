"""Call the synthetic effects service without access to its private SQLite file."""

import argparse
import json
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("create", "read"))
    parser.add_argument("--url", required=True, help="service base URL")
    parser.add_argument("--operation-id", required=True)
    parser.add_argument("--amount", type=int)
    parser.add_argument("--key")
    args = parser.parse_args()
    url = args.url.rstrip("/") + "/effects"
    if args.action == "create":
        if args.amount is None:
            parser.error("create requires --amount")
        headers = {"Content-Type": "application/json"}
        if args.key:
            headers["Idempotency-Key"] = args.key
        request = Request(url, json.dumps({"operation_id": args.operation_id,
                                          "amount": args.amount}).encode(), headers)
    else:
        request = Request(url + "?" + urlencode({"operation_id": args.operation_id}))
    try:
        response = urlopen(request, timeout=10)
    except HTTPError as error:
        response = error
    with response:
        print(json.dumps({"status": response.status, "body": json.load(response)}))


if __name__ == "__main__":
    main()
