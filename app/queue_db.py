"""Connection-per-operation queue port; atomic claim and restart recovery."""
import json
import sqlite3
import time
from contextlib import contextmanager

class QueueDB:
    def __init__(self, path):
        self.path = path
        with self.connect() as db:
            db.executescript("""CREATE TABLE IF NOT EXISTS orders
              (id TEXT PRIMARY KEY, owner TEXT, created REAL, status TEXT, options TEXT, error TEXT, meta TEXT);
              CREATE TABLE IF NOT EXISTS explore
              (id TEXT PRIMARY KEY, recipe TEXT, recipe_kind TEXT, tags TEXT, visible INTEGER, created REAL);
              CREATE TABLE IF NOT EXISTS provider_requests (day TEXT PRIMARY KEY, used INTEGER NOT NULL);
              CREATE TABLE IF NOT EXISTS likes (item TEXT, owner TEXT, PRIMARY KEY(item,owner));""")
    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=20)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()
    def add(self, oid, owner, options):
        with self.connect() as db:
            db.execute("INSERT INTO orders VALUES (?,?,?,?,?,?,?)",
                       (oid,owner,time.time(),"queued",json.dumps(options),None,None))
    def reserve_provider_request(self, cap):
        """One durable, installation-wide slot per dispatched image POST."""
        day = time.strftime("%Y-%m-%d", time.gmtime())
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT OR IGNORE INTO provider_requests VALUES (?, 0)", (day,))
            return db.execute("UPDATE provider_requests SET used=used+1 WHERE day=? AND used<?",
                              (day, cap)).rowcount == 1

    def get(self, oid):
        with self.connect() as db:
            row=db.execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone()
            return dict(row) if row else None
    def recent(self, owner, admin=False):
        with self.connect() as db:
            rows=db.execute("SELECT id,status,created FROM orders WHERE owner=? ORDER BY created DESC LIMIT 50",(owner,)).fetchall()
            return [dict(r) for r in rows]
    def recover(self):
        with self.connect() as db:
            # Never silently re-bill an interrupted provider request.
            db.execute("UPDATE orders SET status='failed',error='interrupted' WHERE status='processing'")
    def claim(self):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT * FROM orders WHERE status='queued' ORDER BY created,id LIMIT 1").fetchone()
            if row:
                db.execute("UPDATE orders SET status='processing' WHERE id=?", (row["id"],))
                return dict(row)
    def finish(self, oid, meta=None, error=None):
        with self.connect() as db:
            db.execute("UPDATE orders SET status=?,meta=?,error=? WHERE id=?",
                       ("failed" if error else "done", json.dumps(meta or {}),error,oid))
    def explore(self, admin=False):
        with self.connect() as db:
            rows=db.execute("SELECT e.*, (SELECT count(*) FROM likes WHERE item=e.id) AS likes FROM explore e "
                            + ("" if admin else "WHERE visible=1 ") + "ORDER BY created DESC").fetchall()
            return [dict(r) for r in rows]
