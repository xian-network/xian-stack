"""Smoke-test the BDS schema and the chart bot's pair discovery query."""
import argparse
import json
import time
import urllib.request

GET_PAIRS = """query GetPairs {
    allEvents(condition: {contract: "con_pairs", event: "PairCreated"}) {
        edges {
            node {
                dataIndexed
                data
            }
        }
    }
}"""


def query(endpoint, operation):
    payload = json.dumps({"query": operation, "variables": {}}).encode()
    request = urllib.request.Request(endpoint, payload, {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=6) as response:
        result = json.load(response)
    if result.get("errors") or not result.get("data"):
        raise ValueError(f"{operation.split()[1]} failed")
    return result["data"]


def check_graphql(endpoint, min_pairs=0):
    schema = query(endpoint, "query CheckSchema { __schema { mutationType { name } } }")
    if schema["__schema"]["mutationType"] is not None:
        raise ValueError("GraphQL mutations are exposed")
    start = time.monotonic()
    edges = query(endpoint, GET_PAIRS)["allEvents"]["edges"]
    if len(edges) < min_pairs:
        raise ValueError(f"GetPairs returned only {len(edges)} pairs")
    for edge in edges:
        node = edge["node"]
        for field in ("dataIndexed", "data"):
            if node[field] is None:
                raise ValueError(f"GetPairs returned null {field}")
    return f"pairs={len(edges)} get_pairs_ms={(time.monotonic() - start) * 1000:.0f}"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("endpoint", help="Full URL including /graphql")
    parser.add_argument("--min-pairs", type=int, default=0)
    args = parser.parse_args()
    print(check_graphql(args.endpoint, args.min_pairs))
