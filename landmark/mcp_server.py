"""Expose Landmark to other agents as an MCP server (JSON-RPC 2.0 over stdio).

Any MCP client, such as Claude Code, Claude Desktop or Cursor, can list cases,
reproduce a defect and get a proposed diff, read run records, and check SIE.

Approval stays with a person. By default the server has no approval tool: the
agent gets a run ID and the person approves the exact diff in the Landmark web
workbench, which shares the same run store. Start the server with
``--allow-approve`` only for a client that asks the person before each tool call;
even then, approval must quote the run's review digest.

Run:  python -m landmark.mcp_server [--allow-approve]
"""

import argparse
import json
import logging
import os
from pathlib import Path
import sys

from .library import Library
from .storage import RunStore
from .workflow import Workflow, WorkflowError, load_cases


ROOT = Path(__file__).resolve().parents[1]
PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")
SERVER_INFO = {"name": "landmark", "version": "1.0.0"}
INSTRUCTIONS = (
    "Landmark reproduces accessibility defects in Chromium, uses Superlinked SIE to choose a repair "
    "playbook and to find the upstream Bootstrap pull requests that fixed similar issues, and proposes "
    "an exact HTML diff. It never edits without a person's approval and re-verifies every approved edit "
    "in a fresh browser. Start with list_cases, then analyze_case."
)

CASE_ID = {"type": "string", "description": "A case ID from list_cases, e.g. checkout."}
RUN_ID = {"type": "string", "description": "The 32-character run ID returned by analyze_case."}

TOOLS = {
    "list_cases": {
        "description": "List the accessibility cases Landmark can work on, with each case's issue report and upstream pull request.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "annotations": {"title": "List cases", "readOnlyHint": True, "openWorldHint": False},
    },
    "analyze_case": {
        "description": (
            "Reproduce a case's defect in Chromium, rank repair playbooks with SIE, retrieve upstream "
            "precedents with SIE, and propose an HTML diff when the browser and SIE agree. Changes no "
            "source: it records a run that a person can approve. Optionally pass a different issue report."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"caseId": CASE_ID, "report": {"type": "string", "maxLength": 4000,
                                                          "description": "Optional issue text to use instead of the case's own report."}},
            "required": ["caseId"], "additionalProperties": False,
        },
        "annotations": {"title": "Analyze case", "readOnlyHint": False, "destructiveHint": False,
                        "idempotentHint": False, "openWorldHint": True},
    },
    "get_run": {
        "description": "Read a run's current status, checks, diff, SIE results and timestamped tool log. Use it after a person approves in the workbench.",
        "inputSchema": {"type": "object", "properties": {"runId": RUN_ID}, "required": ["runId"],
                        "additionalProperties": False},
        "annotations": {"title": "Get run", "readOnlyHint": True, "openWorldHint": False},
    },
    "sie_status": {
        "description": "Report which Superlinked SIE deployment Landmark is using (self-hosted, Serverless or recorded replay) and the model.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "annotations": {"title": "SIE status", "readOnlyHint": True, "openWorldHint": True},
    },
}

APPROVE_TOOL = {
    "description": (
        "Approve a proposed diff and verify it in a fresh Chromium session. Only call this after the person "
        "has read the diff and said yes. The digest must be the run's review digest from analyze_case."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {"runId": RUN_ID, "digest": {"type": "string", "description": "The run's 64-character review digest."}},
        "required": ["runId", "digest"], "additionalProperties": False,
    },
    "annotations": {"title": "Approve and verify", "readOnlyHint": False, "destructiveHint": False,
                    "idempotentHint": True, "openWorldHint": False},
}


def summarize(run, *, workbench=None):
    """The parts of a run record an agent needs, without the browser witness."""
    precedents = run.get("precedents") or {}
    summary = {
        "runId": run["id"],
        "caseId": run["caseId"],
        "status": run["status"],
        "decision": run["decision"],
        "sie": {"mode": run["engine"], "model": run["model"],
                "playbookRanking": [{"playbook": r["title"], "score": r["score"]} for r in run["rankings"]]},
        "precedents": {"mode": precedents.get("mode"), "embedModel": precedents.get("embedModel"),
                       "rerankModel": precedents.get("rerankModel"),
                       "results": [{"pr": p["pr"], "title": p["title"], "url": p["url"]}
                                   for p in precedents.get("results") or []]},
        "before": run["before"],
        "after": run["after"],
        "diff": run["diff"],
        "digest": run["digest"],
        "events": run["events"],
    }
    if run["status"] == "proposed":
        summary["nextStep"] = (
            "A person must approve this diff. Ask them to open the Landmark workbench"
            + (f" at {workbench}" if workbench else "")
            + ", select this case and choose Approve & verify, then call get_run."
        )
    return summary


class Server:
    def __init__(self, workflow, *, allow_approve=False, workbench=None):
        self.workflow = workflow
        self.allow_approve = allow_approve
        self.workbench = workbench

    def tools(self):
        tools = dict(TOOLS)
        if self.allow_approve:
            tools["approve_run"] = APPROVE_TOOL
        return [{"name": name, **spec} for name, spec in tools.items()]

    def handle(self, message):
        """Return the JSON-RPC response for one message, or None for notifications."""
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
            return _error(message.get("id") if isinstance(message, dict) else None, -32600, "Invalid request")
        method, params, request_id = message["method"], message.get("params") or {}, message.get("id")
        if "id" not in message:
            return None
        if method == "initialize":
            requested = params.get("protocolVersion") if isinstance(params, dict) else None
            return _result(request_id, {
                "protocolVersion": requested if requested in PROTOCOLS else PROTOCOLS[0],
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": SERVER_INFO,
                "instructions": INSTRUCTIONS,
            })
        if method == "ping":
            return _result(request_id, {})
        if method == "tools/list":
            return _result(request_id, {"tools": self.tools()})
        if method == "tools/call":
            if not isinstance(params, dict) or not isinstance(params.get("name"), str):
                return _error(request_id, -32602, "Provide a tool name")
            arguments = params.get("arguments") or {}
            if not isinstance(arguments, dict):
                return _error(request_id, -32602, "Tool arguments must be an object")
            if params["name"] not in {tool["name"] for tool in self.tools()}:
                return _error(request_id, -32602, f"Unknown tool: {params['name']}")
            return _result(request_id, self.call(params["name"], arguments))
        return _error(request_id, -32601, f"Method not found: {method}")

    def call(self, name, arguments):
        try:
            content = getattr(self, f"_{name}")(**arguments)
        except TypeError:
            return _tool_error("The tool arguments do not match its input schema.")
        except WorkflowError as exc:
            return _tool_error(str(exc))
        return {"content": [{"type": "text", "text": json.dumps(content, indent=1)}],
                "structuredContent": content, "isError": False}

    def _list_cases(self):
        cases = self.workflow.workspace()["cases"]
        return {"cases": [{"id": c["id"], "title": c["title"], "kind": c.get("kind", "local"),
                           "report": c["report"], "upstreamPullRequest": c.get("url")} for c in cases]}

    def _analyze_case(self, caseId, report=None):
        return summarize(self.workflow.analyze(caseId, report), workbench=self.workbench)

    def _get_run(self, runId):
        return summarize(self.workflow.get_run(runId), workbench=self.workbench)

    def _approve_run(self, runId, digest):
        return summarize(self.workflow.approve(runId, digest), workbench=self.workbench)

    def _sie_status(self):
        return self.workflow.get_engine_info()


def _result(request_id, result):
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _error(request_id, code, message):
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def _tool_error(message):
    return {"content": [{"type": "text", "text": message}], "isError": True}


def serve(server, stdin=sys.stdin, stdout=sys.stdout):
    for line in stdin:
        if not line.strip():
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            response = _error(None, -32700, "Parse error")
        else:
            try:
                response = server.handle(message)
            except Exception:
                logging.exception("MCP request failed")
                response = _error(message.get("id") if isinstance(message, dict) else None, -32603, "Internal error")
        if response is not None:
            stdout.write(json.dumps(response) + "\n")
            stdout.flush()


def main():
    parser = argparse.ArgumentParser(description="Serve Landmark's tools over MCP (stdio).")
    parser.add_argument("--allow-approve", action="store_true",
                        help="Expose approve_run, for clients that ask the person before every tool call.")
    parser.add_argument("--workbench", default="http://127.0.0.1:4173",
                        help="Workbench address to show people when a diff needs approval.")
    arguments = parser.parse_args()
    logging.basicConfig(stream=sys.stderr, level=logging.WARNING)
    data_directory = Path(os.environ.get("LANDMARK_DATA_DIR", ROOT / ".landmark"))
    workflow = Workflow(RunStore(data_directory), load_cases(ROOT / "cases"), library=Library(data_directory))
    serve(Server(workflow, allow_approve=arguments.allow_approve, workbench=arguments.workbench))


if __name__ == "__main__":
    main()
