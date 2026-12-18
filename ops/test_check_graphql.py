import io
import json
import unittest
from unittest.mock import patch

from check_graphql import check_graphql


def response(payload):
    return io.BytesIO(json.dumps(payload).encode())


class CheckGraphQLTest(unittest.TestCase):
    endpoint = "https://example.test/graphql"

    def probe(self, pairs, minimum=0):
        schema = response({"data": {"__schema": {"mutationType": None}}})
        with patch("urllib.request.urlopen", side_effect=[schema, response(pairs)]):
            return check_graphql(self.endpoint, minimum)

    def test_pairs(self):
        node = {"data": {"pair": "1"}, "dataIndexed": {"token0": "A", "token1": "B"}}
        data = {"allEvents": {"edges": [{"node": node}]}}
        self.assertIn("pairs=1", self.probe({"data": data}, 1))

    def test_http_success_with_graphql_timeout(self):
        with self.assertRaisesRegex(ValueError, "GetPairs"):
            self.probe({"errors": [{"message": "statement timeout"}], "data": None})

    def test_exposed_mutations(self):
        schema = response({"data": {"__schema": {"mutationType": {"name": "Mutation"}}}})
        with patch("urllib.request.urlopen", return_value=schema):
            with self.assertRaisesRegex(ValueError, "mutations"):
                check_graphql(self.endpoint)

    def test_empty_chain(self):
        empty = {"data": {"allEvents": {"edges": []}}}
        self.assertIn("pairs=0", self.probe(empty))
        with self.assertRaisesRegex(ValueError, "GetPairs"):
            self.probe(empty, 1)


if __name__ == "__main__":
    unittest.main()
