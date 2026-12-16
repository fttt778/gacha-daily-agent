import json
import unittest

from gacha_agent.mcp_client import ToolResult, parse_sse_messages


class ParseSseTests(unittest.TestCase):
    def test_single_event(self):
        body = 'event: message\ndata: {"jsonrpc":"2.0","id":1,"result":{"ok":true}}\n\n'
        msgs = parse_sse_messages(body)
        self.assertEqual(len(msgs), 1)
        self.assertEqual(msgs[0]["result"]["ok"], True)

    def test_multiline_data_and_garbage(self):
        body = 'data: {"a":\ndata: 1}\n\ndata: not-json\n\n: keepalive\n\n'
        msgs = parse_sse_messages(body)
        self.assertEqual(msgs[0], {"a": 1})

    def test_json_list_payload(self):
        body = 'data: [{"id":1},{"id":2}]\n\n'
        msgs = parse_sse_messages(body)
        self.assertEqual([m["id"] for m in msgs], [1, 2])


class ToolResultTests(unittest.TestCase):
    def test_unwrap_mcp2_result_list(self):
        res = ToolResult(structured={"result": [{"task_id": "a"}, {"task_id": "b"}]})
        self.assertEqual(res.json(), [{"task_id": "a"}, {"task_id": "b"}])

    def test_text_json_fallback(self):
        res = ToolResult(contents=['{"state": "success"}'])
        self.assertEqual(res.json(), {"state": "success"})

    def test_multiple_json_chunks(self):
        res = ToolResult(contents=['{"a": 1}', '{"a": 2}'])
        self.assertEqual(res.json(), [{"a": 1}, {"a": 2}])

    def test_empty(self):
        self.assertIsNone(ToolResult().json())


if __name__ == "__main__":
    unittest.main()
