import json
import sqlite3
import threading
from functools import lru_cache

from app.config import get_settings
from app.models import User, now_iso
from app.storage.repo import Repository

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(user_id TEXT PRIMARY KEY, name TEXT, role TEXT, markets TEXT, categories TEXT);
CREATE TABLE IF NOT EXISTS briefs(brief_id TEXT PRIMARY KEY, batch_id TEXT, manager_id TEXT, week TEXT, status TEXT,
    verdict TEXT, body TEXT, created_at TEXT, updated_at TEXT, updated_by TEXT);
CREATE TABLE IF NOT EXISTS approvals(id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, ref TEXT, thread_id TEXT,
    payload TEXT, status TEXT, created_at TEXT, resolved_by TEXT, resolved_at TEXT);
CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, owner TEXT, source TEXT,
    created_by TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS audit_log(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, actor TEXT, action TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS traces(id INTEGER PRIMARY KEY AUTOINCREMENT, trace_id TEXT, event TEXT);
CREATE INDEX IF NOT EXISTS ix_traces ON traces(trace_id);
"""

ALL_CATS = ["Dresses", "Denim", "Knitwear", "Tops", "Shoes", "Accessories"]
SEED_USERS = [
    User(user_id="mgr_de", name="Germany Trading Manager", role="trading_manager", markets=["DE"], categories=ALL_CATS),
    User(user_id="mgr_fr", name="France Trading Manager", role="trading_manager", markets=["FR"], categories=ALL_CATS),
    User(user_id="mgr_uk", name="UK Trading Manager", role="trading_manager", markets=["UK"], categories=ALL_CATS),
    User(user_id="mgr_nordics", name="NL/SE Trading Manager", role="trading_manager", markets=["NL", "SE"], categories=ALL_CATS),
    User(user_id="hot", name="Head of Trading", role="head_of_trading"),
    User(user_id="analyst1", name="Trading Analyst", role="analyst"),
    User(user_id="auditor1", name="Auditor", role="auditor"),
]


class SQLiteRepository(Repository):
    def __init__(self, path: str):
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        with self.lock:
            self.conn.executescript(SCHEMA)
        for u in SEED_USERS:
            if not self.get_user(u.user_id):
                self.upsert_user(u)

    def _exec(self, sql, args=()):
        with self.lock:
            cur = self.conn.execute(sql, args)
            self.conn.commit()
            return cur

    def _all(self, sql, args=()):
        with self.lock:
            return [dict(r) for r in self.conn.execute(sql, args).fetchall()]

    # users
    def get_user(self, user_id):
        rows = self._all("SELECT * FROM users WHERE user_id=?", (user_id,))
        if not rows:
            return None
        r = rows[0]
        return User(user_id=r["user_id"], name=r["name"], role=r["role"],
                    markets=json.loads(r["markets"]), categories=json.loads(r["categories"]))

    def list_users(self, role=None):
        rows = self._all("SELECT user_id FROM users" + (" WHERE role=?" if role else "") + " ORDER BY user_id",
                         (role,) if role else ())
        return [self.get_user(r["user_id"]) for r in rows]

    def upsert_user(self, u):
        self._exec("INSERT OR REPLACE INTO users VALUES(?,?,?,?,?)",
                   (u.user_id, u.name, u.role, json.dumps(u.markets), json.dumps(u.categories)))

    # briefs
    def save_brief(self, b):
        self._exec("INSERT OR REPLACE INTO briefs VALUES(?,?,?,?,?,?,?,?,?,?)",
                   (b["brief_id"], b["batch_id"], b["manager_id"], b["week"], b["status"], b["verdict"],
                    json.dumps(b), now_iso(), now_iso(), "system"))

    def _brief(self, r):
        b = json.loads(r["body"])
        b.update(status=r["status"], updated_by=r["updated_by"], updated_at=r["updated_at"])
        return b

    def get_brief(self, brief_id):
        rows = self._all("SELECT * FROM briefs WHERE brief_id=?", (brief_id,))
        return self._brief(rows[0]) if rows else None

    def latest_brief(self, manager_id):
        rows = self._all("SELECT * FROM briefs WHERE manager_id=? ORDER BY created_at DESC, rowid DESC LIMIT 1", (manager_id,))
        return self._brief(rows[0]) if rows else None

    def list_briefs(self, batch_id=None, status=None):
        sql, args = "SELECT * FROM briefs WHERE 1=1", []
        if batch_id:
            sql += " AND batch_id=?"; args.append(batch_id)
        if status:
            sql += " AND status=?"; args.append(status)
        return [self._brief(r) for r in self._all(sql + " ORDER BY manager_id", args)]

    def set_brief_status(self, brief_id, status, by=""):
        self._exec("UPDATE briefs SET status=?, updated_by=?, updated_at=? WHERE brief_id=?", (status, by, now_iso(), brief_id))

    # approvals
    def add_approval(self, kind, ref, thread_id, payload):
        existing = self._all("SELECT id FROM approvals WHERE kind=? AND ref=? AND status='pending'", (kind, ref))
        if existing:
            return existing[0]["id"]
        return self._exec("INSERT INTO approvals(kind,ref,thread_id,payload,status,created_at) VALUES(?,?,?,?,?,?)",
                          (kind, ref, thread_id, json.dumps(payload), "pending", now_iso())).lastrowid

    def resolve_approval(self, approval_id, status, by):
        self._exec("UPDATE approvals SET status=?, resolved_by=?, resolved_at=? WHERE id=?", (status, by, now_iso(), approval_id))

    def _appr(self, r):
        r["payload"] = json.loads(r["payload"])
        return r

    def list_approvals(self, status="pending"):
        sql = "SELECT * FROM approvals" + (" WHERE status=?" if status else "") + " ORDER BY id"
        return [self._appr(r) for r in self._all(sql, (status,) if status else ())]

    def get_approval(self, approval_id):
        rows = self._all("SELECT * FROM approvals WHERE id=?", (approval_id,))
        return self._appr(rows[0]) if rows else None

    # tasks
    def add_task(self, title, owner, source, created_by):
        return self._exec("INSERT INTO tasks(title,owner,source,created_by,created_at) VALUES(?,?,?,?,?)",
                          (title, owner, source, created_by, now_iso())).lastrowid

    def list_tasks(self):
        return self._all("SELECT * FROM tasks ORDER BY id")

    # audit + traces
    def audit(self, actor, action, detail):
        self._exec("INSERT INTO audit_log(ts,actor,action,detail) VALUES(?,?,?,?)", (now_iso(), actor, action, json.dumps(detail)))

    def list_audit(self, limit=200):
        rows = self._all("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,))
        for r in rows:
            r["detail"] = json.loads(r["detail"])
        return rows

    def add_trace_event(self, event):
        self._exec("INSERT INTO traces(trace_id,event) VALUES(?,?)", (event["trace_id"], json.dumps(event)))

    def get_trace(self, trace_id):
        return [json.loads(r["event"]) for r in self._all("SELECT event FROM traces WHERE trace_id=? ORDER BY id", (trace_id,))]


@lru_cache
def get_repo() -> Repository:
    return SQLiteRepository(str(get_settings().path("app.db")))
