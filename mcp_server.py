#!/usr/bin/env python3
import json, sys, os
from typing import Any, Dict

# Support running as a script (no package context)
if __package__ is None or __package__ == "":
    sys.path.append(os.path.dirname(__file__))
    from db import GuideDB  # type: ignore
    from tools import Tools  # type: ignore
else:
    from .db import GuideDB
    from .tools import Tools


def list_tools() -> Dict[str, Any]:
    return {"tools": Tools.schemas()}


def db_path() -> str:
    # Default to .local_context/draftguide.db if .local_context exists
    if os.path.isdir('.local_context'):
        return os.environ.get('GUIDE_DB_PATH', os.path.join('.local_context', 'draftguide.db'))
    return os.environ.get('GUIDE_DB_PATH', 'draftguide.db')


def main():
    db = GuideDB(db_path())
    db.init()
    tools = Tools(db)

    while True:
        line = sys.stdin.readline()
        if not line:
            break
        try:
            req = json.loads(line)
            _id = req.get('id')
            method = req.get('method')
            if 'id' not in req:
                # Notifications such as notifications/initialized have no reply.
                continue
            if method == 'initialize':
                resp = {"jsonrpc": "2.0", "id": _id, "result": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "student-guide-mcp", "version": "0.1.0"},
                }}
            elif method == 'ping':
                resp = {"jsonrpc": "2.0", "id": _id, "result": {}}
            elif method == 'tools/list':
                resp = {"jsonrpc": "2.0", "id": _id, "result": list_tools()}
            elif method == 'tools/call':
                p = req.get('params') or {}
                name = p.get('name')
                args = p.get('arguments') or {}
                try:
                    res = tools.call(name, args)
                    resp = {"jsonrpc": "2.0", "id": _id, "result": res}
                except Exception as e:
                    resp = {"jsonrpc": "2.0", "id": _id, "error": {"code": -32603, "message": f"Internal error: {e}"}}
            else:
                resp = {"jsonrpc": "2.0", "id": _id, "error": {"code": -32601, "message": "Method not found"}}
        except Exception as e:
            resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {e}"}}
        sys.stdout.write(json.dumps(resp) + "\n")
        sys.stdout.flush()


if __name__ == '__main__':
    main()
