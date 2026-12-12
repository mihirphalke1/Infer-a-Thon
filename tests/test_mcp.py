import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from landmark.library import Library
from landmark.mcp_server import Server, serve
from landmark.storage import RunStore
from landmark.workflow import Workflow, load_cases

from test_workflow import heading_browser_state, ranking


ROOT = Path(__file__).resolve().parents[1]


class MCPTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = RunStore(directory.name)
        inspector = Mock(side_effect=[heading_browser_state(), heading_browser_state(repaired=True)])
        self.workflow = Workflow(self.store, load_cases(ROOT / "cases"), library=Library(directory.name),
                                 rank_report=lambda report: ranking("heading"),
                                 get_engine_info=lambda: {"mode": "live", "label": "Live SIE"},
                                 inspect_source=inspector, find_precedents=lambda report: None)

    def exchange(self, server, *messages):
        stdout = io.StringIO()
        serve(server, io.StringIO("".join(json.dumps(m) + "\n" for m in messages)), stdout)
        return [json.loads(line) for line in stdout.getvalue().splitlines()]

    def call(self, server, name, arguments=None, request_id=1):
        (response,) = self.exchange(server, {"jsonrpc": "2.0", "id": request_id, "method": "tools/call",
                                             "params": {"name": name, "arguments": arguments or {}}})
        return response["result"]

    def test_handshake_and_tool_list(self):
        responses = self.exchange(
            Server(self.workflow),
            {"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t"}}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        )
        self.assertEqual(len(responses), 2)
        self.assertEqual(responses[0]["result"]["protocolVersion"], "2025-06-18")
        names = {tool["name"] for tool in responses[1]["result"]["tools"]}
        self.assertEqual(names, {"list_cases", "analyze_case", "get_run", "sie_status", "check_page", "check_url",
                                 "apply_suggestions", "get_report", "get_pull_request", "get_fixed_page"})

    def test_agent_cannot_approve_without_the_opt_in(self):
        server = Server(self.workflow)
        run = self.call(server, "analyze_case", {"caseId": "checkout"})["structuredContent"]
        self.assertEqual(run["status"], "proposed")
        self.assertIn("A person must approve", run["nextStep"])
        (response,) = self.exchange(server, {"jsonrpc": "2.0", "id": 9, "method": "tools/call",
                                             "params": {"name": "approve_run",
                                                        "arguments": {"runId": run["runId"], "digest": run["digest"]}}})
        self.assertEqual(response["error"]["code"], -32602)
        self.assertEqual(self.store.get(run["runId"])[0]["status"], "proposed")

    def test_opted_in_approval_is_bound_to_the_digest_and_verified(self):
        server = Server(self.workflow, allow_approve=True)
        run = self.call(server, "analyze_case", {"caseId": "checkout"})["structuredContent"]
        wrong = self.call(server, "approve_run", {"runId": run["runId"], "digest": "a" * 64})
        self.assertTrue(wrong["isError"])
        verified = self.call(server, "approve_run", {"runId": run["runId"], "digest": run["digest"]})
        self.assertEqual(verified["structuredContent"]["status"], "verified")
        self.assertTrue(all(check["passed"] for check in verified["structuredContent"]["after"]))
        self.assertEqual(self.call(server, "get_run", {"runId": run["runId"]})["structuredContent"]["status"], "verified")

    def test_bad_input_becomes_a_tool_error(self):
        server = Server(self.workflow)
        self.assertTrue(self.call(server, "analyze_case", {"caseId": "missing"})["isError"])
        self.assertTrue(self.call(server, "analyze_case", {"case": "checkout"})["isError"])
        cases = self.call(server, "list_cases")["structuredContent"]["cases"]
        self.assertIn("checkout", {case["id"] for case in cases})

    def test_a_website_is_reported_on_and_bad_addresses_become_tool_errors(self):
        self.assertTrue(self.call(Server(self.workflow), "check_url", {"url": "http://localhost/"})["isError"])

    def test_malformed_lines_get_json_rpc_errors(self):
        stdout = io.StringIO()
        serve(Server(self.workflow), io.StringIO("not json\n[]\n"), stdout)
        codes = [json.loads(line)["error"]["code"] for line in stdout.getvalue().splitlines()]
        self.assertEqual(codes, [-32700, -32600])


if __name__ == "__main__":
    unittest.main()
