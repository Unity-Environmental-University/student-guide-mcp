import os
import sqlite3
import time
import json
from typing import Any, Dict, List, Optional


class GuideDB:
    def __init__(self, path: str):
        self.path = path
        os.makedirs(os.path.dirname(path) or '.', exist_ok=True)

    def conn(self):
        return sqlite3.connect(self.path)

    def init(self):
        with self.conn() as c:
            c.execute("PRAGMA journal_mode=WAL;")
            c.execute(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                  id TEXT PRIMARY KEY,
                  user_key TEXT NOT NULL,
                  name TEXT,
                  course_id TEXT,
                  assignment_id TEXT,
                  profile_key TEXT,
                  created_at TEXT
                )
                """
            )
            c.execute(
                """
                CREATE TABLE IF NOT EXISTS intents (
                  session_id TEXT PRIMARY KEY,
                  purpose TEXT,
                  audience TEXT,
                  constraints_json TEXT,
                  rubric_keywords_json TEXT,
                  updated_at TEXT
                )
                """
            )
            c.execute(
                """
                CREATE TABLE IF NOT EXISTS excerpts (
                  id TEXT PRIMARY KEY,
                  session_id TEXT NOT NULL,
                  label TEXT,
                  text TEXT NOT NULL,
                  created_at TEXT
                )
                """
            )
            c.execute(
                """
                CREATE TABLE IF NOT EXISTS analyses (
                  id TEXT PRIMARY KEY,
                  session_id TEXT NOT NULL,
                  kind TEXT NOT NULL,
                  source_id TEXT,
                  payload_json TEXT NOT NULL,
                  created_at TEXT
                )
                """
            )
            c.execute(
                """
                CREATE TABLE IF NOT EXISTS plans (
                  id TEXT PRIMARY KEY,
                  session_id TEXT NOT NULL,
                  created_at TEXT
                )
                """
            )
            c.execute(
                """
                CREATE TABLE IF NOT EXISTS plan_actions (
                  id TEXT PRIMARY KEY,
                  plan_id TEXT NOT NULL,
                  seq INTEGER,
                  title TEXT,
                  why TEXT,
                  instructions TEXT,
                  verify TEXT,
                  artifact TEXT,
                  timebox_min INTEGER,
                  status TEXT
                )
                """
            )
            c.commit()

    def uid(self) -> str:
        return hex(int(time.time() * 1000000))[2:][-8:]

    def create_session(
        self,
        user_key: str,
        name: Optional[str] = None,
        course_id: Optional[str] = None,
        assignment_id: Optional[str] = None,
        profile_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        sid = self.uid()
        now = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
        with self.conn() as c:
            c.execute(
                "INSERT INTO sessions(id,user_key,name,course_id,assignment_id,profile_key,created_at) VALUES(?,?,?,?,?,?,?)",
                (sid, user_key, name, course_id, assignment_id, profile_key, now),
            )
            c.commit()
        return {"id": sid, "user_key": user_key, "name": name}

    def set_intent(
        self,
        session_id: str,
        purpose: Optional[str],
        audience: Optional[str],
        constraints: Optional[List[str]],
        rubric_keywords: Optional[List[str]],
    ) -> Dict[str, Any]:
        now = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
        with self.conn() as c:
            c.execute(
                "REPLACE INTO intents(session_id,purpose,audience,constraints_json,rubric_keywords_json,updated_at) VALUES(?,?,?,?,?,?)",
                (
                    session_id,
                    purpose or '',
                    audience or '',
                    json.dumps(constraints or []),
                    json.dumps(rubric_keywords or []),
                    now,
                ),
            )
            c.commit()
        return {"updated": True}

    def add_excerpt(self, session_id: str, text: str, label: Optional[str]) -> Dict[str, Any]:
        eid = self.uid()
        now = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
        with self.conn() as c:
            c.execute(
                "INSERT INTO excerpts(id,session_id,label,text,created_at) VALUES(?,?,?,?,?)",
                (eid, session_id, label or '', text, now),
            )
            c.commit()
        return {"id": eid}

    def save_analysis(self, session_id: str, kind: str, source_id: Optional[str], payload: Dict[str, Any]) -> Dict[str, Any]:
        aid = self.uid()
        now = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
        with self.conn() as c:
            c.execute(
                "INSERT INTO analyses(id,session_id,kind,source_id,payload_json,created_at) VALUES(?,?,?,?,?,?)",
                (aid, session_id, kind, source_id or '', json.dumps(payload, ensure_ascii=False), now),
            )
            c.commit()
        return {"id": aid}

    def create_plan(self, session_id: str, actions: List[Dict[str, Any]]) -> Dict[str, Any]:
        pid = self.uid()
        now = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
        with self.conn() as c:
            c.execute("INSERT INTO plans(id,session_id,created_at) VALUES(?,?,?)", (pid, session_id, now))
            seq = 1
            for a in actions:
                aid = self.uid()
                c.execute(
                    """
                    INSERT INTO plan_actions(id,plan_id,seq,title,why,instructions,verify,artifact,timebox_min,status)
                    VALUES(?,?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        aid,
                        pid,
                        seq,
                        a.get('title', ''),
                        a.get('by', a.get('why', '')),
                        a.get('instructions', ''),
                        a.get('verify', ''),
                        a.get('artifact', ''),
                        int(a.get('timebox_min', 10)),
                        'pending',
                    ),
                )
                seq += 1
            c.commit()
        return {"id": pid, "actions": len(actions)}

    def latest_plan_id(self, session_id: str) -> Optional[str]:
        with self.conn() as c:
            row = c.execute("SELECT id FROM plans WHERE session_id=? ORDER BY created_at DESC LIMIT 1", (session_id,)).fetchone()
            return row[0] if row else None

    def get_latest_plan_actions(self, session_id: str) -> List[Dict[str, Any]]:
        pid = self.latest_plan_id(session_id)
        if not pid:
            return []
        with self.conn() as c:
            rows = c.execute(
                "SELECT seq,title,why,instructions,verify,artifact,timebox_min,status FROM plan_actions WHERE plan_id=? ORDER BY seq ASC",
                (pid,),
            ).fetchall()
            return [
                {
                    "seq": r[0],
                    "title": r[1],
                    "why": r[2],
                    "instructions": r[3],
                    "verify": r[4],
                    "artifact": r[5],
                    "timebox_min": r[6],
                    "status": r[7],
                }
                for r in rows
            ]

    def set_action_status(self, session_id: str, seq: int, status: str) -> Dict[str, Any]:
        pid = self.latest_plan_id(session_id)
        if not pid:
            return {"updated": 0}
        with self.conn() as c:
            c.execute("UPDATE plan_actions SET status=? WHERE plan_id=? AND seq=?", (status, pid, seq))
            c.commit()
        return {"updated": 1}

    def export_session(self, session_id: str) -> Dict[str, Any]:
        with self.conn() as c:
            srow = c.execute(
                "SELECT id,user_key,name,course_id,assignment_id,profile_key,created_at FROM sessions WHERE id=?",
                (session_id,),
            ).fetchone()
            irow = c.execute(
                "SELECT purpose,audience,constraints_json,rubric_keywords_json,updated_at FROM intents WHERE session_id=?",
                (session_id,),
            ).fetchone()
            ex = [
                {
                    "id": r[0],
                    "label": r[2],
                    "text": r[3],
                    "created_at": r[4],
                }
                for r in c.execute(
                    "SELECT id,session_id,label,text,created_at FROM excerpts WHERE session_id=? ORDER BY created_at ASC",
                    (session_id,),
                ).fetchall()
            ]
            an = [
                {
                    "id": r[0],
                    "kind": r[2],
                    "source_id": r[3],
                    "payload": json.loads(r[4] or '{}'),
                    "created_at": r[5],
                }
                for r in c.execute(
                    "SELECT id,session_id,kind,source_id,payload_json,created_at FROM analyses WHERE session_id=? ORDER BY created_at ASC",
                    (session_id,),
                ).fetchall()
            ]
            plans = []
            for p in c.execute("SELECT id,created_at FROM plans WHERE session_id=? ORDER BY created_at DESC", (session_id,)).fetchall():
                actions = [
                    {
                        "seq": r[2],
                        "title": r[3],
                        "why": r[4],
                        "instructions": r[5],
                        "verify": r[6],
                        "artifact": r[7],
                        "timebox_min": r[8],
                        "status": r[9],
                    }
                    for r in c.execute(
                        "SELECT id,plan_id,seq,title,why,instructions,verify,artifact,timebox_min,status FROM plan_actions WHERE plan_id=? ORDER BY seq ASC",
                        (p[0],),
                    ).fetchall()
                ]
                plans.append({"id": p[0], "created_at": p[1], "actions": actions})

        out: Dict[str, Any] = {
            "session": {
                "id": srow[0],
                "user_key": srow[1],
                "name": srow[2],
                "course_id": srow[3],
                "assignment_id": srow[4],
                "profile_key": srow[5],
                "created_at": srow[6],
            },
            "intent": {
                "purpose": irow[0] if irow else '',
                "audience": irow[1] if irow else '',
                "constraints": json.loads(irow[2] or '[]') if irow else [],
                "rubric_keywords": json.loads(irow[3] or '[]') if irow else [],
                "updated_at": irow[4] if irow else None,
            },
            "excerpts": ex,
            "analyses": an,
            "plans": plans,
        }
        return out
