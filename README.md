# Student Guide MCP (Agent-First Coaching)

Minimal MCP stdio server to scaffold student thinking (no drafting). Provides agent-first tools:
- guide_suggest_moves, guide_validate_reply, guide_upsert_structured/fields
- coaching flow (optional), plan generation, story export (optional)

Quickstart:
```bash
python3 mcp_server.py
```

Config:
- GUIDE_DB_PATH: path to SQLite (default .local_context/draftguide.db if present)
- GUIDE_USE_LLM=1: enable on-box LLM tailoring (optional; strict JSON, no drafting)
