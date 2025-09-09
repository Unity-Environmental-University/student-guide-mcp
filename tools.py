import json
import os
import re
import urllib.request, urllib.error
from typing import Any, Dict, List
try:
    from .db import GuideDB  # type: ignore
except Exception:
    from db import GuideDB  # type: ignore
try:
    from .llm_adapter import (
        llm_enabled,
        generate_ui as llm_generate_ui,
        evaluate_input as llm_evaluate_input,
        llm_plan,
        llm_structured_extract,
    )
except Exception:
    def llm_enabled() -> bool:
        return False
    def llm_generate_ui(context: Dict[str, Any], state: Dict[str, Any], feedback: str = "") -> Dict[str, Any]:
        return {}
    def llm_evaluate_input(context: Dict[str, Any], step: str, user_input: Dict[str, Any]):
        return False, ''
    def llm_plan(context: Dict[str, Any], state: Dict[str, Any]):
        return []
    def llm_structured_extract(context: Dict[str, Any], text: str):
        return {}


class Tools:
    def __init__(self, db: GuideDB):
        self.db = db

    @staticmethod
    def schemas() -> List[Dict[str, Any]]:
        return [
            {"name": "guide_handshake", "description": "Start session and select profile", "inputSchema": {"type": "object", "properties": {"user_key": {"type": "string"}, "name": {"type": "string"}, "course_id": {"type": "string"}, "assignment_id": {"type": "string"}, "profile_key": {"type": "string"}}, "required": ["user_key"]}},
            {"name": "set_intent", "description": "Set purpose, audience, constraints, rubric keywords", "inputSchema": {"type": "object", "properties": {"session_id": {"type": "string"}, "purpose": {"type": "string"}, "audience": {"type": "string"}, "constraints": {"type": "array", "items": {"type": "string"}}, "rubric_keywords": {"type": "array", "items": {"type": "string"}}}, "required": ["session_id"]}},
            {"name": "add_excerpt", "description": "Add student text excerpt", "inputSchema": {"type": "object", "properties": {"session_id": {"type": "string"}, "text": {"type": "string"}, "label": {"type": "string"}}, "required": ["session_id", "text"]}},
            {"name": "extract_intent", "description": "Heuristic intent extraction from excerpt", "inputSchema": {"type": "object", "properties": {"session_id": {"type": "string"}, "excerpt_id": {"type": "string"}}, "required": ["session_id", "excerpt_id"]}},
            {"name": "interrogate_support", "description": "Map present vs gaps for argument support", "inputSchema": {"type": "object", "properties": {"session_id": {"type": "string"}, "excerpt_id": {"type": "string"}}, "required": ["session_id", "excerpt_id"]}},
            {"name": "generate_improvement_plan", "description": "Produce 5–7 micro‑actions plan", "inputSchema": {"type": "object", "properties": {"session_id": {"type": "string"}, "timebox_minutes": {"type": "integer"}}, "required": ["session_id"]}},
            {"name": "export_session", "description": "Export full session JSON", "inputSchema": {"type": "object", "properties": {"session_id": {"type": "string"}}, "required": ["session_id"]}},
            {"name": "export_plan_to_kanban", "description": "Create Kanban cards for latest plan actions", "inputSchema": {"type": "object", "properties": {"session_id": {"type": "string"}, "kanban_user_key": {"type": "string"}, "board_key": {"type": "string"}, "column": {"type": "string"}, "title_prefix": {"type": "string"}}, "required": ["session_id","kanban_user_key"]}},
            # Interactive coaching loop (guided, step-by-step)
            {"name": "start_coaching_flow", "description": "Begin guided, step-by-step coaching", "inputSchema": {"type": "object", "properties": {"session_id": {"type": "string"}, "hint_level": {"type": "string"}}, "required": ["session_id"]}},
            {"name": "advance_coaching_flow", "description": "Advance coaching by submitting student input", "inputSchema": {"type": "object", "properties": {"session_id": {"type": "string"}, "step": {"type": "string"}, "input": {"type": "object"}}, "required": ["session_id", "step", "input"]}},
            {"name": "get_coaching_system_prompt", "description": "Return a system prompt to steer an LLM client to run the coaching flow", "inputSchema": {"type": "object", "properties": {}}},
            # Story export and checkpoint coaching
            {"name": "export_plan_to_story", "description": "Attach latest plan to a Story (as a progress note)", "inputSchema": {"type": "object", "properties": {"session_id": {"type": "string"}, "story_user_key": {"type": "string"}, "story_id": {"type": "string"}, "create_new": {"type": "boolean"}, "title": {"type": "string"}, "as_a": {"type": "string"}, "i_want": {"type": "string"}, "so_that": {"type": "string"}}, "required": ["session_id","story_user_key"]}},
            {"name": "checkpoint_coach_ui", "description": "Guided UI for a single checkpoint (action)", "inputSchema": {"type": "object", "properties": {"session_id": {"type": "string"}, "seq": {"type": "integer"}}, "required": ["session_id","seq"]}},
            {"name": "checkpoint_mark_done", "description": "Mark a checkpoint as done", "inputSchema": {"type": "object", "properties": {"session_id": {"type": "string"}, "seq": {"type": "integer"}}, "required": ["session_id","seq"]}},
            # Canvas planner export (student-level) — gated by approval
            {"name": "export_plan_to_canvas_planner", "description": "Create Canvas Planner Notes for latest plan actions (requires approval)", "inputSchema": {"type": "object", "properties": {"session_id": {"type": "string"}, "base_url": {"type": "string"}, "token": {"type": "string"}, "due_date": {"type": "string"}, "prefix": {"type": "string"}, "approved": {"type": "boolean"}, "limit": {"type": "integer"}}, "required": ["session_id"]}},
            # Agent-first conversational tools (for LLMs to plan turns)
            {"name": "guide_suggest_moves", "description": "Given transcript, suggest next conversational moves/questions/checks (agent-facing)", "inputSchema": {"type": "object", "properties": {"session_id": {"type": "string"}, "transcript": {"type": "array", "items": {"type": "object", "properties": {"role": {"type": "string"}, "text": {"type": "string"}}}}, "focus_hint": {"type": "string"}}, "required": ["session_id", "transcript"]}},
            {"name": "guide_validate_reply", "description": "Validate a student reply and return concise feedback cues (agent-facing)", "inputSchema": {"type": "object", "properties": {"session_id": {"type": "string"}, "expected": {"type": "string"}, "reply_text": {"type": "string"}}, "required": ["session_id", "reply_text"]}},
            {"name": "guide_get_agent_prompt", "description": "Return a compact system prompt to steer an LLM to use suggest/validate tools in conversation", "inputSchema": {"type": "object", "properties": {}}},
            # LLM-filled structured template extraction
            {"name": "guide_structured_extract", "description": "Use LLM to fill argument template from latest excerpt (no drafting)", "inputSchema": {"type": "object", "properties": {"session_id": {"type": "string"}}, "required": ["session_id"]}},
            # Direct upsert from the LLM (no parsing) — agent supplies the JSON it built
            {"name": "guide_upsert_structured", "description": "Store/merge a structured argument snapshot provided by the agent LLM", "inputSchema": {"type": "object", "properties": {"session_id": {"type": "string"}, "template": {"type": "object"}}, "required": ["session_id", "template"]}},
            {"name": "guide_upsert_fields", "description": "Upsert flexible fields (claim, reasons, evidence_candidates, warrant, counters)", "inputSchema": {"type": "object", "properties": {"session_id": {"type": "string"}, "fields": {"type": "object"}}, "required": ["session_id", "fields"]}},
        ]

    def _res_text(self, text: str) -> Dict[str, Any]:
        return {"content": [{"type": "text", "text": text}]}

    def call(self, name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        if name == 'guide_handshake':
            s = self.db.create_session(
                args.get('user_key', ''),
                args.get('name'),
                args.get('course_id'),
                args.get('assignment_id'),
                args.get('profile_key'),
            )
            return self._res_text(json.dumps({"session_id": s['id']}))

        if name == 'set_intent':
            res = self.db.set_intent(
                args.get('session_id', ''),
                args.get('purpose'),
                args.get('audience'),
                args.get('constraints') or [],
                args.get('rubric_keywords') or [],
            )
            return self._res_text(json.dumps(res))

        if name == 'add_excerpt':
            res = self.db.add_excerpt(args.get('session_id', ''), args.get('text', ''), args.get('label'))
            return self._res_text(json.dumps(res, ensure_ascii=False))

        if name == 'extract_intent':
            # Grab excerpt text
            session_id = args.get('session_id', '')
            excerpt_id = args.get('excerpt_id', '')
            with self.db.conn() as c:
                row = c.execute("SELECT text FROM excerpts WHERE id=? AND session_id=?", (excerpt_id, session_id)).fetchone()
            text = row[0] if row else ''
            claim, purpose, audience, conf = heuristic_intent(text)
            payload = {"claim": claim, "purpose": purpose, "audience": audience, "confidence": conf}
            self.db.save_analysis(session_id, 'intent_extracted', excerpt_id, payload)
            return self._res_text(json.dumps(payload, ensure_ascii=False))

        if name == 'interrogate_support':
            session_id = args.get('session_id', '')
            excerpt_id = args.get('excerpt_id', '')
            with self.db.conn() as c:
                row = c.execute("SELECT text FROM excerpts WHERE id=? AND session_id=?", (excerpt_id, session_id)).fetchone()
            text = row[0] if row else ''
            analysis = heuristic_support_map(text)
            self.db.save_analysis(session_id, 'support_map', excerpt_id, analysis)
            return self._res_text(json.dumps(analysis, ensure_ascii=False))

        if name == 'generate_improvement_plan':
            session_id = args.get('session_id', '')
            timebox = int(args.get('timebox_minutes', 90) or 90)
            # Load last analyses to decide which actions to include
            with self.db.conn() as c:
                intent_row = c.execute("SELECT purpose,audience,constraints_json,rubric_keywords_json FROM intents WHERE session_id=?", (session_id,)).fetchone()
                purpose = intent_row[0] if intent_row else ''
                audience = intent_row[1] if intent_row else ''
                rubric_keywords = json.loads(intent_row[3] or '[]') if intent_row else []
                smap_row = c.execute("SELECT payload_json FROM analyses WHERE session_id=? AND kind='support_map' ORDER BY created_at DESC LIMIT 1", (session_id,)).fetchone()
            support = json.loads(smap_row[0]) if smap_row else {"gaps": {}}
            actions = plan_from_gaps(support.get('gaps', {}), rubric_keywords, timebox)
            plan = self.db.create_plan(session_id, actions)
            return self._res_text(json.dumps({"plan_id": plan['id'], "actions": actions}, ensure_ascii=False))

        if name == 'export_session':
            session_id = args.get('session_id', '')
            out = self.db.export_session(session_id)
            return self._res_text(json.dumps(out, ensure_ascii=False))

        raise ValueError(f"Unknown tool: {name}")

    # --- Kanban integration helpers ---
    def _kanban_call(self, tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        import subprocess
        import shlex
        call_bin = os.environ.get('KANBAN_MCP_CALL')
        if not call_bin:
            # Try repo sibling default
            candidate = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'kanban-mcp', 'bin', 'kanban-mcp-call'))
            if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
                call_bin = candidate
        if not call_bin:
            raise RuntimeError('KANBAN_MCP_CALL not set and default kanban-mcp-call not found')
        payload = json.dumps({
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": tool_name, "arguments": arguments},
        })
        repo_root = os.path.abspath(os.path.join(os.path.dirname(call_bin), '..'))
        proc = subprocess.run([call_bin, payload], capture_output=True, text=True, cwd=repo_root)
        if proc.returncode != 0:
            raise RuntimeError(proc.stderr.strip() or 'kanban call failed')
        try:
            resp = json.loads(proc.stdout.strip().splitlines()[-1])
            if 'result' in resp:
                return resp['result']
        except Exception as e:
            raise RuntimeError(f'kanban parse error: {e}\nOutput: {proc.stdout[:200]}')
        raise RuntimeError('kanban no result')

    def _ensure_kanban_board(self, user_key: str, board_key: str):
        self._kanban_call('kanban_handshake', {"user_key": user_key, "board_key": board_key, "name": "guide"})

    def _kanban_add_card(self, user_key: str, board_key: str, title: str, column: str, description: str) -> Dict[str, Any]:
        res = self._kanban_call('add_card', {"user_key": user_key, "board_key": board_key, "title": title, "column": column, "description": description})
        return res

    # Extend call with export_plan_to_kanban
    def call(self, name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        # Re-dispatch to keep structure clear without duplicating above
        if name not in [s['name'] for s in self.schemas()]:
            raise ValueError(f"Unknown tool: {name}")
        # Map to methods implemented above
        try:
            if name == 'guide_handshake':
                s = self.db.create_session(args.get('user_key',''), args.get('name'), args.get('course_id'), args.get('assignment_id'), args.get('profile_key'))
                return self._res_text(json.dumps({"session_id": s['id']}))
            if name == 'set_intent':
                res = self.db.set_intent(args.get('session_id',''), args.get('purpose'), args.get('audience'), args.get('constraints') or [], args.get('rubric_keywords') or [])
                return self._res_text(json.dumps(res))
            if name == 'add_excerpt':
                res = self.db.add_excerpt(args.get('session_id',''), args.get('text',''), args.get('label'))
                return self._res_text(json.dumps(res, ensure_ascii=False))
            if name == 'extract_intent':
                session_id = args.get('session_id',''); excerpt_id = args.get('excerpt_id','')
                with self.db.conn() as c:
                    row = c.execute("SELECT text FROM excerpts WHERE id=? AND session_id=?", (excerpt_id, session_id)).fetchone()
                text = row[0] if row else ''
                claim, purpose, audience, conf = heuristic_intent(text)
                payload = {"claim": claim, "purpose": purpose, "audience": audience, "confidence": conf}
                self.db.save_analysis(session_id, 'intent_extracted', excerpt_id, payload)
                return self._res_text(json.dumps(payload, ensure_ascii=False))
            if name == 'interrogate_support':
                session_id = args.get('session_id',''); excerpt_id = args.get('excerpt_id','')
                with self.db.conn() as c:
                    row = c.execute("SELECT text FROM excerpts WHERE id=? AND session_id=?", (excerpt_id, session_id)).fetchone()
                text = row[0] if row else ''
                analysis = heuristic_support_map(text)
                self.db.save_analysis(session_id, 'support_map', excerpt_id, analysis)
                return self._res_text(json.dumps(analysis, ensure_ascii=False))
            if name == 'generate_improvement_plan':
                session_id = args.get('session_id',''); timebox = int(args.get('timebox_minutes', 90) or 90)
                with self.db.conn() as c:
                    intent_row = c.execute("SELECT purpose,audience,constraints_json,rubric_keywords_json FROM intents WHERE session_id=?", (session_id,)).fetchone()
                    rubric_keywords = json.loads(intent_row[3] or '[]') if intent_row else []
                    smap_row = c.execute("SELECT payload_json FROM analyses WHERE session_id=? AND kind='support_map' ORDER BY created_at DESC LIMIT 1", (session_id,)).fetchone()
                support = json.loads(smap_row[0]) if smap_row else {"gaps": {}}
                actions = plan_from_gaps(support.get('gaps', {}), rubric_keywords, timebox)
                plan = self.db.create_plan(session_id, actions)
                return self._res_text(json.dumps({"plan_id": plan['id'], "actions": actions}, ensure_ascii=False))
            if name == 'export_session':
                session_id = args.get('session_id',''); out = self.db.export_session(session_id)
                return self._res_text(json.dumps(out, ensure_ascii=False))
            if name == 'export_plan_to_kanban':
                session_id = args.get('session_id','')
                k_user = args.get('kanban_user_key','')
                board_key = args.get('board_key') or 'default'
                column = args.get('column') or 'current_sprint'
                prefix = args.get('title_prefix') or ''
                snapshot = self.db.export_session(session_id)
                plans = snapshot.get('plans') or []
                if not plans:
                    return self._res_text(json.dumps({"exported": 0, "error": "no plan"}))
                actions = plans[-1].get('actions') or []
                self._ensure_kanban_board(k_user, board_key)
                exported = []
                for a in actions:
                    title = ((prefix + ' ') if prefix else '') + a.get('title','')
                    desc = f"Why: {a.get('why','')}\nInstructions: {a.get('instructions','')}\nVerify: {a.get('verify','')}\nArtifact: {a.get('artifact','')}\nTimebox: {a.get('timebox_min','')}m"
                    ext_type = 'guide-plan'
                    ext_id = f"{session_id}:{a.get('seq', '')}:{a.get('title','')[:24]}"
                    res = self._kanban_call('add_card', {
                        "user_key": k_user,
                        "board_key": board_key,
                        "title": title,
                        "column": column,
                        "description": desc,
                        "external_type": ext_type,
                        "external_id": ext_id,
                    })
                    exported.append(res)
                return self._res_text(json.dumps({"exported": len(exported)}))
            if name == 'start_coaching_flow':
                session_id = args.get('session_id','')
                hint = args.get('hint_level') or 'full'
                state = {"step": "intent", "data": {}, "hint_level": hint}
                self.db.save_analysis(session_id, 'coach_state', None, state)
                ui = self._coaching_prompt_with_context(session_id, state)
                llm_present = build_llm_presentation(ui)
                return self._res_text(json.dumps({"state": state, "ui": ui, "llm_present": llm_present}, ensure_ascii=False))
            if name == 'advance_coaching_flow':
                session_id = args.get('session_id',''); step = args.get('step',''); user_input = args.get('input') or {}
                # Load last state
                with self.db.conn() as c:
                    r = c.execute("SELECT payload_json FROM analyses WHERE session_id=? AND kind='coach_state' ORDER BY created_at DESC LIMIT 1", (session_id,)).fetchone()
                state = json.loads(r[0]) if r else {"step": step, "data": {}}
                ok, feedback = self._evaluate_step_with_context(session_id, step, user_input)
                if not ok:
                    # return same step with feedback
                    ui = self._coaching_prompt_with_context(session_id, state, feedback)
                    llm_present = build_llm_presentation(ui)
                    return self._res_text(json.dumps({"state": state, "ui": ui, "llm_present": llm_present, "feedback": feedback}, ensure_ascii=False))
                # Merge and advance
                state['data'][step] = user_input
                next_step = next_step_for(step, state)
                state['step'] = next_step
                self.db.save_analysis(session_id, 'coach_state', None, state)
                ui = self._coaching_prompt_with_context(session_id, state)
                # Optionally synthesize plan when complete
                if next_step == 'complete':
                    # Build a minimal plan from collected data
                    actions = self._plan_with_context(session_id, state)
                    self.db.create_plan(session_id, actions)
                    llm_present = build_llm_presentation(ui)
                    return self._res_text(json.dumps({"state": state, "ui": ui, "llm_present": llm_present, "plan_actions": actions}, ensure_ascii=False))
                llm_present = build_llm_presentation(ui)
                return self._res_text(json.dumps({"state": state, "ui": ui, "llm_present": llm_present}, ensure_ascii=False))
            if name == 'get_coaching_system_prompt':
                prompt = (
                    "You are a writing coach that scaffolds thinking without drafting. "
                    "Follow steps: intent → reasons → evidence → warrant → counter. "
                    "At each step: present concise prompt, collect fields, provide a small checklist, validate for specificity/length/completeness, and advance. "
                    "Never write content for the student; only structure and questions. "
                    "Return UI specs as JSON with keys: step, prompt, fields, checklist, next_label, feedback."
                )
                return self._res_text(prompt)
            if name == 'export_plan_to_story':
                session_id = args.get('session_id','')
                ukey = args.get('story_user_key','')
                story_id = args.get('story_id')
                create_new = bool(args.get('create_new'))
                if not story_id and not create_new:
                    return self._res_text(json.dumps({"error": "provide story_id or set create_new"}))
                # Ensure story exists or create it
                if not story_id:
                    title = args.get('title') or f"Improvement Plan {session_id}"
                    as_a = args.get('as_a') or 'As a student'
                    i_want = args.get('i_want') or 'I want a concrete improvement plan'
                    so_that = args.get('so_that') or 'So that I can revise effectively'
                    new_story = self._story_create(ukey, title, as_a, i_want, so_that)
                    story_id = new_story.get('id')
                # Build plan summary note
                actions = self.db.get_latest_plan_actions(session_id)
                if not actions:
                    return self._res_text(json.dumps({"error": "no plan actions"}))
                lines = ["Improvement Plan Checkpoints:"]
                for a in actions:
                    lines.append(f"- [{a.get('status','pending')}] {a.get('seq')}. {a.get('title')} (verify: {a.get('verify')})")
                note = "\n".join(lines)
                # Fetch current phase and update progress note without changing phase
                phase = self._story_get_phase(ukey, story_id) or 'developing'
                self._story_update(ukey, story_id, phase, note)
                return self._res_text(json.dumps({"story_id": story_id, "added_note": True}))
            if name == 'checkpoint_coach_ui':
                session_id = args.get('session_id',''); seq = int(args.get('seq', 0) or 0)
                actions = self.db.get_latest_plan_actions(session_id)
                action = next((a for a in actions if a.get('seq') == seq), None)
                if not action:
                    return self._res_text(json.dumps({"error": "action not found"}))
                ui = {
                    "step": f"checkpoint-{seq}",
                    "prompt": f"Checkpoint: {action.get('title')}\nInstructions: {action.get('instructions')}\nVerification: {action.get('verify')}",
                    "fields": [{"name": "evidence_of_completion", "type": "string", "label": "Describe what you produced (artifact)"}],
                    "checklist": [action.get('verify','')],
                    "next_label": "Mark done"
                }
                return self._res_text(json.dumps({"ui": ui}, ensure_ascii=False))
            if name == 'checkpoint_mark_done':
                session_id = args.get('session_id',''); seq = int(args.get('seq', 0) or 0)
                out = self.db.set_action_status(session_id, seq, 'done')
                return self._res_text(json.dumps(out))
            if name == 'export_plan_to_canvas_planner':
                session_id = args.get('session_id','')
                base_url = args.get('base_url') or os.environ.get('CANVAS_BASE_URL','')
                token = args.get('token') or os.environ.get('CANVAS_API_TOKEN_STUDENT','')
                due_date = args.get('due_date')  # ISO date optional
                prefix = args.get('prefix') or 'Checkpoint'
                approved = bool(args.get('approved', False))
                limit = int(args.get('limit', 7) or 7)
                actions = self.db.get_latest_plan_actions(session_id)[:limit]
                if not actions:
                    return self._res_text(json.dumps({"error": "no plan actions"}))
                preview = [
                    {
                        "title": f"{prefix}: {a.get('title')}",
                        "details": f"Why: {a.get('why','')}\nVerify: {a.get('verify','')}\nArtifact: {a.get('artifact','')}\nTimebox: {a.get('timebox_min','')}m",
                        "due_date": due_date or None,
                    }
                    for a in actions
                ]
                if not approved:
                    return self._res_text(json.dumps({"requires_approval": True, "preview": preview}))
                if not base_url or not token:
                    return self._res_text(json.dumps({"error": "missing Canvas base_url/token (args or env)"}))
                created = 0
                errors = []
                for item in preview:
                    try:
                        self._canvas_post_planner_note(base_url, token, item['title'], item['details'], item.get('due_date'))
                        created += 1
                    except Exception as e:
                        errors.append(str(e))
                return self._res_text(json.dumps({"created": created, "errors": errors}))
            if name == 'guide_suggest_moves':
                session_id = args.get('session_id','')
                transcript = args.get('transcript') or []
                focus_hint = (args.get('focus_hint') or '').lower()
                ctx = _session_context(self.db, session_id)
                text = ctx.get('excerpt','')
                support = heuristic_support_map(text)
                moves = build_moves(ctx, transcript, support, focus_hint)
                return self._res_text(json.dumps(moves, ensure_ascii=False))
            if name == 'guide_validate_reply':
                session_id = args.get('session_id','')
                expected = (args.get('expected') or '').lower()
                reply = args.get('reply_text','')
                ctx = _session_context(self.db, session_id)
                ok, fb = evaluate_step(expected or 'generic', {expected or 'text': reply})
                if llm_enabled():
                    lok, lfb = llm_evaluate_input(ctx, expected or 'generic', {expected or 'text': reply})
                    if lfb:
                        ok, fb = lok, lfb
                cues = {"ok": ok, "feedback": fb or "", "say": (fb or "Looks good—let’s move on.")}
                return self._res_text(json.dumps(cues, ensure_ascii=False))
            if name == 'guide_get_agent_prompt':
                prompt = (
                    "You are a writing coach agent. Use guide_structured_extract to seed a structured snapshot; you may instead build it yourself and call guide_upsert_structured with strict JSON. "
                    "Use guide_suggest_moves to plan each turn: get goals, one probing question, checks, and a tiny micro‑action. "
                    "Ask one thing at a time, keep it short, and never draft prose. "
                    "After the student replies, call guide_validate_reply to sanity‑check and reflect back one concise cue, then continue."
                )
                return self._res_text(prompt)
            if name == 'guide_structured_extract':
                session_id = args.get('session_id','')
                ctx = _session_context(self.db, session_id)
                text = ctx.get('excerpt','')
                if llm_enabled() and text:
                    obj = llm_structured_extract(ctx, text)
                    if obj:
                        return self._res_text(json.dumps({"filled": True, "template": obj}, ensure_ascii=False))
                # Fallback heuristic template
                claim, purpose, audience, _ = heuristic_intent(text)
                reasons = extract_reasons(text)
                tmpl = {
                    "claim": claim,
                    "reasons": reasons[:3],
                    "evidence_candidates": [
                        {"reason": r, "types": ["policy", "peer-reviewed", "legal guidance"]}
                        for r in reasons[:2]
                    ],
                    "potential_warrant": "",
                    "counterpoints": [],
                    "uncertainties": [],
                    "confidence": "low",
                }
                return self._res_text(json.dumps({"filled": False, "template": tmpl}, ensure_ascii=False))
            if name == 'guide_upsert_structured':
                session_id = args.get('session_id','')
                tmpl = args.get('template') or {}
                if not isinstance(tmpl, dict):
                    return self._res_text(json.dumps({"error": "template must be object"}))
                # Store as analyses kind=structured_template
                self.db.save_analysis(session_id, 'structured_template', None, tmpl)
                return self._res_text(json.dumps({"stored": True}))
            if name == 'guide_upsert_fields':
                session_id = args.get('session_id','')
                fields = args.get('fields') or {}
                if not isinstance(fields, dict):
                    return self._res_text(json.dumps({"error": "fields must be object"}))
                # Merge with latest structured template if present
                current = _latest_structured(self.db, session_id) or {}
                merged = _merge_structured(current, fields)
                self.db.save_analysis(session_id, 'structured_template', None, merged)
                return self._res_text(json.dumps({"stored": True}))
        except Exception as e:
            return self._res_text(json.dumps({"error": str(e)}))



def heuristic_intent(text: str):
    # Very light heuristic: pick first meaningful sentence as claim
    sentences = re.split(r"(?<=[.!?])\s+", text.strip()) if text else []
    claim = ''
    for s in sentences:
        if len(s.split()) >= 6:
            claim = s.strip()
            break
    if not claim and sentences:
        claim = sentences[0].strip()
    # Heuristic purpose/audience hints
    lower = text.lower()
    purpose = 'argue' if any(k in lower for k in ['argue', 'because', 'should']) else 'inform'
    audience = 'peers' if any(k in lower for k in ['class', 'peer', 'students']) else 'instructor'
    conf = 'medium' if claim else 'low'
    return claim, purpose, audience, conf


def heuristic_support_map(text: str) -> Dict[str, Any]:
    lower = text.lower()
    # Lightweight reason detection beyond keyword "because"
    reasons = extract_reasons(text)
    present = {
        'reasons': 1 if len(reasons) > 0 else 0,
        'evidence_refs': 1 if any(k in lower for k in ['for example', 'according', 'data', 'study', 'source']) else 0,
        'warrants': 1 if any(k in lower for k in ['therefore', 'thus', 'hence', 'so that']) else 0,
        'counterarguments': 1 if any(k in lower for k in ['however', 'although', 'on the other hand', 'counter']) else 0,
    }
    gaps = {
        'reasons': 'missing' if present['reasons'] == 0 else 'ok',
        'evidence': 'missing' if present['evidence_refs'] == 0 else 'ok',
        'warrant': 'implicit' if present['warrants'] == 0 else 'ok',
        'counterargument': 'missing' if present['counterarguments'] == 0 else 'ok',
    }
    questions = []
    if gaps['reasons'] != 'ok':
        questions.append('What are two concrete reasons that directly support your claim?')
    if gaps['evidence'] != 'ok':
        questions.append('What evidence (course sources, data) can substantiate each reason?')
    if gaps['warrant'] != 'ok':
        questions.append('What is the one-sentence link that explains why your reasons imply your claim?')
    if gaps['counterargument'] != 'ok':
        questions.append('What credible counterexample would a skeptic raise, and how will you address it?')
    next_two = questions[:2] or [
        'Summarize your claim in 15 words using a because/therefore structure.',
        'List two reasons you can support with specific sources.',
    ]
    out = {
        'present': present,
        'gaps': gaps,
        'questions': questions,
        'next_two_actions': next_two,
    }
    if reasons:
        out['detected_reasons'] = reasons[:3]
    return out


def plan_from_gaps(gaps: Dict[str, Any], rubric_keywords: List[str], timebox_minutes: int) -> List[Dict[str, Any]]:
    # Simple deterministic plan driven by gaps
    kw = ', '.join(rubric_keywords[:3]) if rubric_keywords else ''
    actions: List[Dict[str, Any]] = []
    def add(title, why, instructions, verify, artifact, tb):
        actions.append({
            'title': title,
            'why': why,
            'instructions': instructions,
            'verify': verify,
            'artifact': artifact,
            'timebox_min': tb,
        })

    add('Thesis one-liner', f'Anchor your revision{("; rubric: " + kw) if kw else ""}',
        'Write a 12–18 word claim using a "because … therefore …" structure in your own words.',
        'You can restate it in one sentence without qualifiers.', 'claim.txt', 10)

    if gaps.get('reasons') != 'ok':
        add('List two reasons', 'Support sufficiency',
            'List two concrete reasons that directly support your claim. Avoid vague phrasing.',
            'Each reason is specific and testable.', 'reasons.md', 15)

    if gaps.get('evidence') != 'ok':
        add('Evidence notes', 'Evidence relevance',
            'For each reason, capture one quote or data point with a citation stub.',
            'Each note clearly ties to a reason.', 'evidence.json', 20)

    if gaps.get('warrant') != 'ok':
        add('Warrant sketch', 'Reasoning clarity',
            'Write a one-sentence explanation of why your reasons imply your claim for this audience.',
            'A peer can identify the warrant in one sentence.', 'warrant.txt', 10)

    if gaps.get('counterargument') != 'ok':
        add('Counterexample and response', 'Anticipate a skeptic',
            'Describe one credible counterexample and how you will address it.',
            'Response engages the counterexample directly.', 'counter.md', 15)

    add('Outline pass', 'Coherence and flow',
        'Draft a bullet outline of the argument: claim → reasons → evidence → counter → conclusion.',
        'Outline order is logical and minimal.', 'outline.md', 15)

    # Keep plan size reasonable (5–7 actions)
    return actions[:7]


# --- Coaching flow helpers ---
def coaching_prompt(state: Dict[str, Any], feedback: str = "") -> Dict[str, Any]:
    step = state.get('step','intent')
    hint = state.get('hint_level','full')
    ui: Dict[str, Any] = {"step": step, "feedback": feedback}
    if step == 'intent':
        ui.update({
            "prompt": "Write your thesis as a 12–18 word one‑liner using 'because … therefore …' in your own words.",
            "fields": [{"name": "claim", "label": "Thesis one‑liner", "type": "string"}],
            "checklist": ["Specific, arguable, scoped", "States a because/therefore relation"],
            "next_label": "Submit thesis",
        })
    elif step == 'reasons':
        ui.update({
            "prompt": "List two concrete reasons that directly support your thesis.",
            "fields": [{"name": "reason1", "type": "string"}, {"name": "reason2", "type": "string"}],
            "checklist": ["Each reason is specific", "No filler or vague language"],
            "next_label": "Submit reasons",
        })
    elif step == 'evidence':
        ui.update({
            "prompt": "For each reason, name one source or evidence type you can use (no quotes yet).",
            "fields": [
                {"name": "evidence1", "type": "string", "label": "Evidence for reason 1"},
                {"name": "evidence2", "type": "string", "label": "Evidence for reason 2"},
            ],
            "checklist": ["Evidence is relevant to the reason", "Source is appropriate"],
            "next_label": "Submit evidence choices",
        })
    elif step == 'warrant':
        ui.update({
            "prompt": "In one sentence, explain why your reasons imply your claim for this audience (the warrant).",
            "fields": [{"name": "warrant", "type": "string"}],
            "checklist": ["States a clear link from reasons to claim"],
            "next_label": "Submit warrant",
        })
    elif step == 'counter':
        ui.update({
            "prompt": "Name one credible counterexample or counterargument and how you will respond.",
            "fields": [{"name": "counter", "type": "string"}, {"name": "response", "type": "string"}],
            "checklist": ["Counter is credible", "Response engages it directly"],
            "next_label": "Submit counter",
        })
    elif step == 'complete':
        ui.update({
            "prompt": "Plan synthesized. You can review actions and start executing.",
            "fields": [],
            "checklist": [],
            "next_label": "Done",
        })
    return ui

def _session_context(db: GuideDB, session_id: str) -> Dict[str, Any]:
    with db.conn() as c:
        irow = c.execute("SELECT purpose,audience,constraints_json,rubric_keywords_json FROM intents WHERE session_id=?", (session_id,)).fetchone()
        erow = c.execute("SELECT text FROM excerpts WHERE session_id=? ORDER BY created_at DESC LIMIT 1", (session_id,)).fetchone()
    ctx = {
        "intent": {
            "purpose": irow[0] if irow else '',
            "audience": irow[1] if irow else '',
        },
        "rubric_keywords": (json.loads(irow[3]) if (irow and irow[3]) else []),
        "excerpt": (erow[0] if erow else ''),
    }
    # Include latest structured template if present
    try:
        ctx["structured"] = _latest_structured(db, session_id)
    except Exception:
        ctx["structured"] = {}
    return ctx

def _latest_structured(db: GuideDB, session_id: str) -> Dict[str, Any]:
    with db.conn() as c:
        r = c.execute("SELECT payload_json FROM analyses WHERE session_id=? AND kind='structured_template' ORDER BY created_at DESC LIMIT 1", (session_id,)).fetchone()
        return (json.loads(r[0]) if r else {})

def _merge_structured(current: Dict[str, Any], fields: Dict[str, Any]) -> Dict[str, Any]:
    merged = dict(current)
    for k, v in fields.items():
        # simple override; arrays override fully
        merged[k] = v
    return merged



def evaluate_step(step: str, data: Dict[str, Any]) -> (bool, str):
    text = lambda k: (data.get(k) or '').strip()
    if step == 'intent':
        c = text('claim')
        if len(c.split()) < 8:
            return False, 'Make the thesis at least ~12 words and use a because/therefore structure.'
        return True, ''
    if step == 'reasons':
        r1, r2 = text('reason1'), text('reason2')
        if not r1 or not r2:
            return False, 'Provide two specific reasons.'
        if len(r1) < 8 or len(r2) < 8:
            return False, 'Make each reason concrete (one short sentence each).'
        return True, ''
    if step == 'evidence':
        e1, e2 = text('evidence1'), text('evidence2')
        if not e1 or not e2:
            return False, 'Name one evidence/source for each reason.'
        return True, ''
    if step == 'warrant':
        w = text('warrant')
        if len(w.split()) < 6:
            return False, 'State a single sentence that links reasons to claim.'
        return True, ''
    if step == 'counter':
        if not text('counter') or not text('response'):
            return False, 'Provide both a counterexample and your response.'
        return True, ''
    return True, ''


def next_step_for(current: str, state: Dict[str, Any]) -> str:
    order = ['intent', 'reasons', 'evidence', 'warrant', 'counter', 'complete']
    try:
        i = order.index(current)
        return order[i+1]
    except Exception:
        return 'complete'


def plan_from_coaching(state: Dict[str, Any]) -> List[Dict[str, Any]]:
    d = state.get('data', {})
    actions: List[Dict[str, Any]] = []
    def add(title, why, instructions, verify, artifact, tb):
        actions.append({
            'title': title, 'why': why, 'instructions': instructions, 'verify': verify, 'artifact': artifact, 'timebox_min': tb
        })
    add('Thesis one-liner', 'Anchor your revision', 'Save your thesis as a 12–18 word one-liner.', 'Single clear sentence present.', 'claim.txt', 10)
    if 'reasons' in d:
        add('List two reasons', 'Support sufficiency', 'Write two concrete reasons that support your claim.', 'Two specific reasons present.', 'reasons.md', 15)
    if 'evidence' in d:
        add('Evidence notes', 'Evidence relevance', 'Capture one quote/data point for each reason (with citation stub).', 'Each note ties to a reason.', 'evidence.json', 20)
    if 'warrant' in d:
        add('Warrant sketch', 'Reasoning clarity', 'Write one sentence linking reasons to claim for your audience.', 'Warrant is explicit.', 'warrant.txt', 10)
    if 'counter' in d:
        add('Counterexample and response', 'Anticipate a skeptic', 'Describe one credible counterexample and how you will address it.', 'Response engages it directly.', 'counter.md', 15)
    add('Outline pass', 'Coherence and flow', 'Bullet outline: claim → reasons → evidence → counter → conclusion.', 'Logical minimal order.', 'outline.md', 15)
    return actions[:7]

# Instance methods to bridge LLM with context
def _Tools__ctx(self) -> None:  # type: ignore
    pass

def _coaching_context(self, session_id: str) -> Dict[str, Any]:
    return _session_context(self.db, session_id)

def _coaching_prompt_with_context(self, session_id: str, state: Dict[str, Any], feedback: str = "") -> Dict[str, Any]:
    ctx = _session_context(self.db, session_id)
    if llm_enabled():
        ui = llm_generate_ui(ctx, state, feedback)
        if ui.get('prompt'):
            return ui
    return coaching_prompt(state, feedback)

def _evaluate_step_with_context(self, session_id: str, step: str, user_input: Dict[str, Any]):
    ctx = _session_context(self.db, session_id)
    if llm_enabled():
        ok, fb = llm_evaluate_input(ctx, step, user_input)
        if fb:
            return ok, fb
    return evaluate_step(step, user_input)

def _plan_with_context(self, session_id: str, state: Dict[str, Any]) -> List[Dict[str, Any]]:
    ctx = _session_context(self.db, session_id)
    if llm_enabled():
        actions = llm_plan(ctx, state)
        if actions:
            return actions
    # Use structured template if present
    structured = _latest_structured(self.db, session_id) or {}
    if structured:
        d = state.get('data', {})
        # Prefer student-provided structure
        s_reasons = structured.get('reasons') or []
        if s_reasons:
            d['reasons'] = {'reason1': s_reasons[0], 'reason2': (s_reasons[1] if len(s_reasons)>1 else '')}
        return plan_from_coaching({'data': d})
    return plan_from_coaching(state)

# Bind helpers onto Tools class so instance methods are available
try:
    Tools._coaching_prompt_with_context = _coaching_prompt_with_context  # type: ignore
    Tools._evaluate_step_with_context = _evaluate_step_with_context  # type: ignore
    Tools._plan_with_context = _plan_with_context  # type: ignore
except Exception:
    pass

    # --- Story integration helpers ---
def _story_cli_path() -> str:
    # Try repo bin wrapper first
    p = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'bin', 'story-goal-cli'))
    if os.path.isfile(p) and os.access(p, os.X_OK):
        return p
    # Fallback to sibling repo path
    q = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'story-goal-mcp', 'story_goal_mcp.py'))
    if os.path.isfile(q):
        return q
    return ''

def _run_story_cli(args_list: List[str]) -> str:
    import subprocess
    cli = _story_cli_path()
    if not cli:
        raise RuntimeError('story-goal-cli not found')
    if cli.endswith('.py'):
        cmd = ['python3', cli] + args_list
        cwd = os.path.dirname(cli)
    else:
        cmd = [cli] + args_list
        cwd = os.path.abspath(os.path.join(os.path.dirname(cli), '..'))
    proc = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or proc.stdout.strip())
    return proc.stdout.strip()

def _parse_json(s: str):
    try:
        return json.loads(s)
    except Exception:
        return {}

def _story_create(user_key: str, title: str, as_a: str, i_want: str, so_that: str) -> Dict[str, Any]:
    out = _run_story_cli(["create-story", user_key, title, as_a, i_want, so_that])
    return _parse_json(out)

def _story_list(user_key: str) -> List[Dict[str, Any]]:
    out = _run_story_cli(["list-stories", user_key])
    return _parse_json(out) or []

def _story_get_phase(user_key: str, story_id: str) -> str:
    stories = _story_list(user_key)
    for s in stories:
        if s.get('id') == story_id:
            return s.get('current_phase') or 'developing'
    return 'developing'

def _story_update(user_key: str, story_id: str, phase: str, notes: str) -> None:
    _run_story_cli(["update-story", user_key, story_id, phase, notes])

    # --- Canvas helpers ---
def _canvas_post_planner_note(base_url: str, token: str, title: str, details: str, todo_date: str = None) -> None:
    # Canvas Planner Notes API: POST /api/v1/planner_notes
    # Params: title, details, todo_date (ISO8601), workflow_state (active)
    if base_url.endswith('/'):
        base_url = base_url[:-1]
    url = f"{base_url}/api/v1/planner_notes"
    payload = {"title": title, "details": details, "workflow_state": "active"}
    if todo_date:
        payload["todo_date"] = todo_date
    data = json.dumps(payload).encode('utf-8')
    req = urllib.request.Request(url, data=data, headers={
        'Authorization': f'Bearer {token}',
        'Content-Type': 'application/json',
        'Accept': 'application/json',
    }, method='POST')
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            _ = resp.read()
    except urllib.error.HTTPError as e:
        detail = e.read().decode('utf-8', errors='ignore') if hasattr(e, 'read') else ''
        raise RuntimeError(f"Canvas HTTP {e.code}: {detail}")

# --- Presentation guidance for LLM clients ---
def build_llm_presentation(ui: Dict[str, Any]) -> Dict[str, Any]:
    step = ui.get('step','')
    prompt = ui.get('prompt','').strip()
    fields = ui.get('fields', [])
    checklist = ui.get('checklist', [])
    next_label = ui.get('next_label', 'Submit')
    # Scripted guidance for an LLM client to present naturally, without drafting content
    message_lines = []
    if prompt:
        message_lines.append(prompt)
    if checklist:
        message_lines.append("Checklist:")
        for item in checklist:
            if item:
                message_lines.append(f"- {item}")
    message_lines.append("Please reply with:")
    for f in fields:
        label = f.get('label') or f.get('name')
        message_lines.append(f"- {label}:")
    script = "\n".join(message_lines)
    return {
        "step": step,
        "assistant_script": script,
        "expect_fields": [f.get('name') for f in fields],
        "constraints": [
            "Do not draft content for the student.",
            "Keep responses concise; focus on structure and decisions.",
            "Echo back key parts of the student's input only when validating.",
        ],
        "submit_label": next_label,
    }

# --- Agent-first move suggestions ---
def build_moves(ctx: Dict[str, Any], transcript: List[Dict[str, str]], support: Dict[str, Any], focus_hint: str = "") -> Dict[str, Any]:
    intent = ctx.get('intent') or {}
    purpose = (intent.get('purpose') or 'argue').lower()
    gaps = (support or {}).get('gaps', {})
    order = ['intent','reasons','evidence','warrant','counter']
    # Decide next focus
    next_focus = focus_hint or 'intent'
    detected_reasons = []
    if support and 'detected_reasons' in support:
        detected_reasons = support['detected_reasons'] or []
    # Prefer structured template if present in analyses
    # (best-effort: look up via context hint not available; caller may pass focus_hint)
    # Prefer to confirm detected reasons, else collect reasons
    if detected_reasons:
        # If evidence is missing, move to evidence; else warrant; else counter
        if gaps.get('evidence') != 'ok':
            next_focus = 'evidence'
        elif gaps.get('warrant') != 'ok':
            next_focus = 'warrant'
        elif gaps.get('counterargument') != 'ok':
            next_focus = 'counter'
        else:
            next_focus = 'outline'
    else:
        for key in order:
            if key in gaps and gaps[key] != 'ok':
                next_focus = key
                break
    if not next_focus:
        next_focus = 'outline'
    # Craft probing questions (offer choices)
    q = []
    if next_focus == 'intent':
        q.extend([
            {"kind":"question","content":"What is your single-sentence thesis in your own words? Try a ‘because … therefore …’ structure.","rationale":"clarify claim"},
            {"kind":"question","content":"Who is your target audience (peers, instructor, general public)? One choice.","rationale":"audience fit"},
        ])
    if next_focus == 'reasons':
        q.extend([
            {"kind":"question","content":"List two concrete reasons that directly support your thesis (one short sentence each).","rationale":"surface reasons"},
            {"kind":"question","content":"Which reason is your strongest, and why?","rationale":"prioritize"},
        ])
    if next_focus == 'evidence':
        if detected_reasons:
            base = "I’m seeing these reasons: " + "; ".join(detected_reasons[:2]) + "."
        else:
            base = ""
        q.extend([
            {"kind":"question","content": (base + " For each, name one source or evidence type you can use." ).strip(),"rationale":"connect evidence"},
            {"kind":"question","content":"Pick one reason. Which source type is best to support it (policy, peer‑reviewed, legal guidance, climate data)? Why?","rationale":"source selection"},
            {"kind":"question","content":"How will you evaluate credibility (authority, relevance, reliability, currency)?","rationale":"evaluate credibility"},
        ])
    if next_focus == 'warrant':
        q.extend([
            {"kind":"question","content":"In one sentence, why do your reasons imply your claim for this audience?","rationale":"make warrant explicit"},
            {"kind":"question","content":"State the underlying assumption that links your reasons to the claim.","rationale":"surface assumption"},
        ])
    if next_focus == 'counter':
        q.extend([
            {"kind":"question","content":"What credible counterexample would a skeptic raise, and how will you respond?","rationale":"anticipate counter"},
            {"kind":"question","content":"What evidence would make that counterexample persuasive, and how would you address it?","rationale":"stress test"},
        ])
    # Checks
    checks = []
    if next_focus == 'intent':
        checks = ["Specific, arguable, scoped", "States a because/therefore relation"]
    elif next_focus == 'reasons':
        checks = ["Two distinct reasons", "Each is specific and testable"]
    elif next_focus == 'evidence':
        checks = ["Evidence maps to a reason", "Source is appropriate"]
    elif next_focus == 'warrant':
        checks = ["Single sentence", "Explains link from reasons to claim"]
    elif next_focus == 'counter':
        checks = ["Counter is credible", "Response engages it directly"]
    # Micro actions (offer 2–3 alternatives)
    micro = []
    if next_focus == 'intent':
        micro = [
            {"title":"Thesis one-liner","instruction":"Write a 12–18 word thesis using ‘because … therefore …’.","verify":"One clear sentence."},
            {"title":"Audience check","instruction":"Name your audience and one implication for tone/scope.","verify":"Audience named + one implication."},
        ]
    elif next_focus == 'reasons':
        micro = [
            {"title":"List two reasons","instruction":"Write two concrete reasons (one line each).","verify":"Two specific reasons present."},
            {"title":"Prioritize a reason","instruction":"Pick the strongest reason and say why in one line.","verify":"Reason + why chosen."},
        ]
    elif next_focus == 'evidence':
        micro = [
            {"title":"Evidence notes","instruction":"Name one source/evidence for each reason.","verify":"Each ties to a reason."},
            {"title":"Policy clause capture","instruction":"Find an NFHS/NCAA (or district) policy and copy one clause that supports your reason (citation stub).","verify":"Clause maps to reason."},
            {"title":"Study key finding","instruction":"Locate a peer‑reviewed study; note one finding/metric + why it’s relevant.","verify":"Finding relevant + explains why."},
        ]
    elif next_focus == 'warrant':
        micro = [
            {"title":"Warrant sketch","instruction":"Write one sentence linking reasons → claim for your audience.","verify":"Link is explicit."},
            {"title":"Assumption test","instruction":"State one assumption your argument relies on.","verify":"Assumption stated clearly."},
        ]
    elif next_focus == 'counter':
        micro = [
            {"title":"Counter and response","instruction":"Describe one counterexample and your response.","verify":"Response addresses counter directly."},
            {"title":"Risk note","instruction":"Note the strongest risk to your claim and a mitigation.","verify":"Risk + mitigation present."},
        ]
    # Summaries (agent facing)
    summaries = []
    if ctx.get('excerpt'):
        first = ctx['excerpt'].strip().split('\n')[0][:200]
        summaries.append({"kind":"heard","content": first})
    if detected_reasons:
        summaries.append({"kind":"detected_reasons","content": detected_reasons[:3]})
    # Source guidance for evidence steps (to help students understand and contextualize sources)
    source_guidance = None
    if next_focus == 'evidence':
        # Prefer agent-provided taxonomy/criteria via structured template; do not hardcode
        structured = ctx.get('structured') or {}
        tax = structured.get('source_taxonomy') or []
        evalc = structured.get('evaluation_criteria') or []
        if tax or evalc:
            source_guidance = {
                **({"categories": tax} if tax else {}),
                **({"evaluation_criteria": evalc} if evalc else {}),
                "note": "Pick the source type that directly supports the specific reason you are making."
            }

    goals = ["Elicit student’s own thinking", "Keep steps tiny and verifiable", f"Advance {next_focus} then reassess"]
    return {
        "goals": goals,
        "questions": q,
        "checks": checks,
        "micro_actions": micro,
        "summaries": summaries,
        "next_focus": next_focus,
        "guardrails": ["No drafting", "Short turns", "Ground in student text"],
        **({"source_guidance": source_guidance} if source_guidance else {}),
    }

# --- Lightweight reason extraction ---
def _split_sentences(text: str) -> List[str]:
    import re
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()]

def extract_reasons(text: str) -> List[str]:
    if not text:
        return []
    sents = _split_sentences(text)
    reason_keywords = [
        'bullying','ostracism','harassment','discrimination','title ix','title 9','fairness','equity','criteria','exclude','exclusion','safety','opportunity'
    ]
    out: List[str] = []
    for s in sents:
        low = s.lower()
        if any(k in low for k in reason_keywords) and len(s.split()) >= 6:
            out.append(s)
        elif any(k in low for k in ['because','due to','as a result']) and len(s.split()) >= 6:
            out.append(s)
    # Deduplicate while keeping order
    seen = set()
    dedup = []
    for s in out:
        if s not in seen:
            seen.add(s)
            dedup.append(s)
    return dedup[:5]
