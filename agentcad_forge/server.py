"""Agent-facing servers: MCP over stdio and a small HTTP JSON API.

Both expose the same tools. An agent harness that speaks MCP can list
the tools, ask for capabilities, validate a spec, and build a model
without shelling out or guessing the file format. The HTTP API does
the same for agents that only have web access to a local service.
"""
from __future__ import annotations

import json
import os
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer

from .capabilities import capabilities
from .templates import get_template, list_templates

TOOLS = [
    {
        "name": "agentcad_forge_capabilities",
        "description": "Everything AgentCAD can do: shapes with "
                       "examples, part fields, formats, limits. "
                       "Call this first.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "agentcad_forge_validate",
        "description": "Check a model spec. Returns plain error codes "
                       "with fixes. No files are written.",
        "inputSchema": {
            "type": "object",
            "properties": {"spec": {"type": "object"}},
            "required": ["spec"],
        },
    },
    {
        "name": "agentcad_forge_build",
        "description": "Validate and build a model spec. Returns the "
                       "report with stats, part table, and text "
                       "previews. Pass out_dir to also write STL, "
                       "OBJ, 3MF, GLB, or PLY files.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "spec": {"type": "object"},
                "out_dir": {"type": "string"},
                "formats": {"type": "array",
                            "items": {"type": "string"}},
                "force": {"type": "boolean"},
            },
            "required": ["spec"],
        },
    },
    {
        "name": "agentcad_forge_templates",
        "description": "List starter specs, or fetch one by name to "
                       "copy and edit.",
        "inputSchema": {
            "type": "object",
            "properties": {"name": {"type": "string"}},
        },
    },
    {
        "name": "agentcad_forge_inspect",
        "description": "Check an existing STL, OBJ, or PLY file: size, "
                       "volume, watertight or not.",
        "inputSchema": {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
    },
    {
        "name": "agentcad_forge_photo_check",
        "description": "Check photo reference notes (views, scale, "
                       "measurements) before building from them.",
        "inputSchema": {
            "type": "object",
            "properties": {"reference": {"type": "object"}},
            "required": ["reference"],
        },
    },
]


def call_tool(name: str, arguments: dict) -> dict:
    """Run one tool. Returns a JSON-able result dict."""
    from .analysis import mesh_stats
    from .cli import build_report, write_outputs
    from .export import read_stl
    from .spec import photo_scale_summary, prepare_spec, \
        validate_photo_reference, validate_spec

    arguments = arguments or {}
    if name == "agentcad_forge_capabilities":
        return capabilities()
    if name == "agentcad_forge_validate":
        prepared, issues = prepare_spec(arguments.get("spec"))
        issues = issues + validate_spec(prepared)
        return {"ok": not any(i["severity"] == "error" for i in issues),
                "issues": issues}
    if name == "agentcad_forge_build":
        spec = arguments.get("spec") or {}
        report, mesh = build_report(spec)
        if mesh is not None and arguments.get("out_dir") and (
                report["ok"] or arguments.get("force")):
            prepared, _ = prepare_spec(spec)
            report["files"] = write_outputs(
                prepared, report, mesh, arguments["out_dir"],
                arguments.get("formats"))
        return report
    if name == "agentcad_forge_templates":
        template_name = arguments.get("name")
        if template_name:
            try:
                return {"name": template_name,
                        "spec": get_template(template_name)}
            except KeyError:
                return {"ok": False,
                        "error": f"unknown template {template_name!r}",
                        "templates": list_templates()}
        return {"templates": list_templates()}
    if name == "agentcad_forge_inspect":
        path = str(arguments.get("path", ""))
        stats = mesh_stats(read_stl(path))
        return {"ok": stats["watertight"], "file": path, "stats": stats}
    if name == "agentcad_forge_photo_check":
        reference = arguments.get("reference")
        issues = validate_photo_reference(reference)
        out = {"ok": not any(i["severity"] == "error" for i in issues),
               "issues": issues}
        if isinstance(reference, dict) and out["ok"]:
            out["summary"] = photo_scale_summary(reference)
        return out
    raise ValueError(f"unknown tool {name!r}")


def handle_mcp_message(message: dict) -> dict | None:
    """One JSON-RPC message in, one response out (or None for
    notifications)."""
    method = message.get("method", "")
    msg_id = message.get("id")
    if msg_id is None:
        return None
    try:
        if method == "initialize":
            result = {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "agentcad-forge", "version": "0.3.1"},
            }
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            params = message.get("params") or {}
            output = call_tool(params.get("name", ""),
                               params.get("arguments") or {})
            result = {
                "content": [{"type": "text",
                             "text": json.dumps(output)}],
                "isError": output.get("ok") is False
                if isinstance(output, dict) else False,
            }
        else:
            return {"jsonrpc": "2.0", "id": msg_id,
                    "error": {"code": -32601,
                              "message": f"method not found: {method}"}}
    except Exception as exc:  # tool errors go back as results, not crashes
        result = {"content": [{"type": "text",
                               "text": json.dumps(
                                   {"ok": False, "error": str(exc)})}],
                  "isError": True}
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def run_mcp(stdin=None, stdout=None) -> int:
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue
        response = handle_mcp_message(message)
        if response is not None:
            stdout.write(json.dumps(response) + "\n")
            stdout.flush()
    return 0


def make_http_server(port: int = 8765, host: str = "127.0.0.1"):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # keep the console quiet
            pass

        def _send(self, payload: dict, status: int = 200) -> None:
            body = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):  # noqa: N802 - http.server naming
            if self.path in ("/", "/capabilities"):
                self._send(capabilities())
            elif self.path == "/templates":
                self._send(call_tool("agentcad_forge_templates", {}))
            elif self.path.startswith("/templates/"):
                self._send(call_tool(
                    "agentcad_forge_templates",
                    {"name": self.path.split("/", 2)[2]}))
            elif self.path == "/health":
                self._send({"ok": True, "service": "agentcad-forge"})
            else:
                self._send({"ok": False, "error": "not found"}, 404)

        def do_POST(self):  # noqa: N802
            length = int(self.headers.get("Content-Length") or 0)
            try:
                payload = json.loads(self.rfile.read(length) or b"{}")
            except json.JSONDecodeError:
                self._send({"ok": False, "error": "body must be JSON"},
                           400)
                return
            routes = {"/validate": "agentcad_forge_validate",
                      "/build": "agentcad_forge_build",
                      "/inspect": "agentcad_forge_inspect",
                      "/photo-check": "agentcad_forge_photo_check"}
            tool = routes.get(self.path)
            if tool is None:
                self._send({"ok": False, "error": "not found"}, 404)
                return
            try:
                result = call_tool(tool, payload)
            except Exception as exc:
                self._send({"ok": False, "error": str(exc)}, 400)
                return
            self._send(result, 200 if result.get("ok", True) else 422)

    return HTTPServer((host, port), Handler)


def run_http(port: int = 8765, host: str = "127.0.0.1") -> int:
    server = make_http_server(port, host)
    print(json.dumps({"ok": True, "service": "agentcad-forge",
                      "url": f"http://{host}:{port}/capabilities"}),
          file=sys.stderr)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0
