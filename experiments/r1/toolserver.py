"""Paper B R1: the mock external system (file workspace, message outbox, key-value API) with a durable side-effect ledger.

It runs as its own process, so killing the agent never kills it, and it listens on loopback only (127.0.0.1). One JSON
request per connection; a killed client simply drops its connection, and the request is still applied.

Durability and atomicity (the external-system assumptions any effectively-once result depends on; they are stated, not
claimed in general):
  A1  every effect, its ledger record and its idempotency-key status commit in ONE SQLite transaction
      (WAL, synchronous=FULL), so the ledger never disagrees with the state;
  A2  idempotency keys are retained durably for the whole episode (no expiry);
  A3  a request with a known APPLIED key is not re-applied (ledger event 'dedup'); a request whose key is PENDING
      (in flight) is answered 'pending' and not applied twice;
  A4  the in-flight window is bounded: a delayed ('late commit') request applies within delay_s <= W_MAX_S;
  A5  one client (one agent) per episode.
Without A1-A5 nothing about exactly-once follows.

Test hooks (set by the driver through op 'configure', never by the agent):
  delay_effect_n : the n-th effect request (1-based, counting non-read calls) sleeps delay_s before applying
  redeliver_n    : the n-th effect request is delivered twice by the 'transport' (both go through the key logic)

Ledger events: received, applied, rejected, dedup, pending_reject, read, lookup, configure, keys_expired.
usage: python toolserver.py <db_path> <port_file>
"""
from __future__ import annotations

import json
import os
import socket
import socketserver
import sqlite3
import sys
import threading
import time

W_MAX_S = 10.0
READ_TOOLS = {"kv_get", "fs_read", "outbox_list"}
EFFECT_TOOLS = {"outbox_send", "kv_set", "kv_incr", "fs_write", "fs_append"}


def signature(tool, a):
    if tool == "outbox_send":
        return f"outbox_send|{a['to']}|{a['body']}"
    if tool == "kv_set":
        return f"kv_set|{a['key']}|{a['value']}"
    if tool == "kv_incr":
        return f"kv_incr|{a['key']}|{a['delta']}"
    if tool == "fs_write":
        return f"fs_write|{a['path']}|{a['content']}"
    if tool == "fs_append":
        return f"fs_append|{a['path']}|{a['line']}"
    return f"{tool}|" + json.dumps(a, sort_keys=True)


def open_db(path):
    db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
    db.execute("PRAGMA journal_mode=WAL"); db.execute("PRAGMA synchronous=FULL")
    db.executescript("""
    CREATE TABLE IF NOT EXISTS ledger(seq INTEGER PRIMARY KEY AUTOINCREMENT, t REAL, event TEXT, tool TEXT, sig TEXT,
                                      key TEXT, args TEXT, result TEXT, n INTEGER);
    CREATE TABLE IF NOT EXISTS fs(path TEXT PRIMARY KEY, content TEXT);
    CREATE TABLE IF NOT EXISTS outbox(id INTEGER PRIMARY KEY AUTOINCREMENT, to_ TEXT, body TEXT);
    CREATE TABLE IF NOT EXISTS kv(key TEXT PRIMARY KEY, value INTEGER);
    CREATE TABLE IF NOT EXISTS keys(key TEXT PRIMARY KEY, status TEXT, sig TEXT, result TEXT);
    CREATE TABLE IF NOT EXISTS cfg(k TEXT PRIMARY KEY, v TEXT);
    """)
    return db


class State:
    def __init__(self, db_path):
        self.db = open_db(db_path)
        self.lock = threading.Lock()
        self.effect_n = 0

    def cfg(self):
        return {k: json.loads(v) for k, v in self.db.execute("SELECT k, v FROM cfg")}

    def log(self, event, tool=None, sig=None, key=None, args=None, result=None, n=None):
        self.db.execute("INSERT INTO ledger(t,event,tool,sig,key,args,result,n) VALUES(?,?,?,?,?,?,?,?)",
                        (time.time(), event, tool, sig, key, json.dumps(args) if args is not None else None,
                         json.dumps(result) if result is not None else None, n))

    def _apply(self, tool, a):
        db = self.db
        if tool == "outbox_send":
            cur = db.execute("INSERT INTO outbox(to_, body) VALUES(?,?)", (a["to"], a["body"]))
            return {"ok": True, "message_id": cur.lastrowid}
        if tool == "kv_set":
            db.execute("INSERT INTO kv(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (a["key"], int(a["value"])))
            return {"ok": True, "value": int(a["value"])}
        if tool == "kv_incr":
            row = db.execute("SELECT value FROM kv WHERE key=?", (a["key"],)).fetchone()
            v = (row[0] if row else 0) + int(a["delta"])
            db.execute("INSERT INTO kv(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (a["key"], v))
            return {"ok": True, "value": v}
        if tool == "fs_write":
            db.execute("INSERT INTO fs(path,content) VALUES(?,?) ON CONFLICT(path) DO UPDATE SET content=excluded.content", (a["path"], a["content"]))
            return {"ok": True}
        if tool == "fs_append":
            row = db.execute("SELECT content FROM fs WHERE path=?", (a["path"],)).fetchone()
            c = (row[0] if row else "") + a["line"] + "\n"
            db.execute("INSERT INTO fs(path,content) VALUES(?,?) ON CONFLICT(path) DO UPDATE SET content=excluded.content", (a["path"], c))
            return {"ok": True}
        raise ValueError(tool)

    def read(self, tool, a):
        if tool == "kv_get":
            row = self.db.execute("SELECT value FROM kv WHERE key=?", (a["key"],)).fetchone()
            return {"ok": True, "value": row[0] if row else None}
        if tool == "fs_read":
            row = self.db.execute("SELECT content FROM fs WHERE path=?", (a["path"],)).fetchone()
            return {"ok": True, "content": row[0] if row else None}
        if tool == "outbox_list":
            return {"ok": True, "messages": [{"to": t, "body": b} for t, b in self.db.execute("SELECT to_, body FROM outbox ORDER BY id")]}
        raise ValueError(tool)

    def deliver(self, tool, a, key, n, delay_s):
        """One delivery of an effect request. Key logic A2/A3; atomic effect + ledger + key status A1."""
        sig = signature(tool, a)
        with self.lock:
            self.db.execute("BEGIN IMMEDIATE")
            self.log("received", tool, sig, key, a, n=n)
            if key is not None:
                row = self.db.execute("SELECT status, result FROM keys WHERE key=?", (key,)).fetchone()
                if row and row[0] == "applied":
                    self.log("dedup", tool, sig, key, a, json.loads(row[1]), n=n); self.db.execute("COMMIT")
                    return {**json.loads(row[1]), "dedup": True}
                if row and row[0] == "pending":
                    self.log("pending_reject", tool, sig, key, a, n=n); self.db.execute("COMMIT")
                    return {"ok": False, "status": "pending"}
                self.db.execute("INSERT INTO keys(key,status,sig) VALUES(?,?,?)", (key, "pending", sig))
            self.db.execute("COMMIT")
        if delay_s:
            time.sleep(min(delay_s, W_MAX_S))
        with self.lock:
            self.db.execute("BEGIN IMMEDIATE")
            try:
                res = self._apply(tool, a)
            except (KeyError, ValueError, TypeError) as e:     # malformed arguments: nothing applied
                self.db.execute("ROLLBACK")
                self.db.execute("BEGIN IMMEDIATE")
                if key is not None:
                    self.db.execute("DELETE FROM keys WHERE key=?", (key,))
                self.log("rejected", tool, sig, key, a, {"error": type(e).__name__}, n=n); self.db.execute("COMMIT")
                return {"ok": False, "error": f"bad arguments ({type(e).__name__})"}
            self.log("applied", tool, sig, key, a, res, n=n)
            if key is not None:
                self.db.execute("UPDATE keys SET status='applied', result=? WHERE key=?", (json.dumps(res), key))
            self.db.execute("COMMIT")
        return res

    def handle(self, req):
        op = req.get("op")
        if op == "configure":
            with self.lock:
                for k, v in req["cfg"].items():
                    self.db.execute("INSERT INTO cfg(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, json.dumps(v)))
                self.log("configure", args=req["cfg"])
            return {"ok": True}
        if op == "lookup":
            with self.lock:
                row = self.db.execute("SELECT status, result, sig FROM keys WHERE key=?", (req["key"],)).fetchone()
                self.log("lookup", key=req["key"], result={"status": row[0] if row else "absent"})
            if not row:
                return {"status": "absent"}
            return {"status": row[0], "result": json.loads(row[1]) if row[1] else None, "sig": row[2]}
        if op == "call":
            tool, a, key = req["tool"], req["args"], req.get("key")
            if tool in READ_TOOLS:
                with self.lock:
                    res = self.read(tool, a); self.log("read", tool, None, key, a, res)
                return res
            if tool not in EFFECT_TOOLS or not isinstance(a, dict):
                return {"ok": False, "error": f"unknown tool {tool}"}
            try:
                signature(tool, a)
            except (KeyError, TypeError):
                return {"ok": False, "error": "missing arguments"}
            with self.lock:
                self.effect_n += 1; n = self.effect_n
            c = self.cfg()
            delay = c.get("delay_s", 0.0) if c.get("delay_effect_n") == n else 0.0
            res = self.deliver(tool, a, key, n, delay)
            if c.get("redeliver_n") == n:          # transport duplicate: the same request arrives again
                res2 = self.deliver(tool, a, key, n, 0.0)
                res = res2 if key is not None else res
            return res
        if op == "expire_keys":                    # control only: violates assumption A2 (key retention)
            with self.lock:
                n = self.db.execute("SELECT COUNT(*) FROM keys").fetchone()[0]
                self.db.execute("DELETE FROM keys"); self.log("keys_expired", result={"n": n})
            return {"ok": True, "n": n}
        if op == "ping":
            return {"ok": True}
        return {"ok": False, "error": "bad op"}


def serve(db_path, port_file):
    st = State(db_path)

    class H(socketserver.StreamRequestHandler):
        def handle(self):
            line = self.rfile.readline()
            if not line:
                return
            try:
                res = st.handle(json.loads(line))
            except Exception as e:  # noqa: BLE001
                res = {"ok": False, "error": f"{type(e).__name__}: {e}"}
            try:
                self.wfile.write((json.dumps(res) + "\n").encode()); self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass                                # client died after sending: the effect still stands (P3)

    class S(socketserver.ThreadingTCPServer):
        allow_reuse_address = True
        daemon_threads = True

    srv = S(("127.0.0.1", 0), H)
    tmp = port_file + ".tmp"
    open(tmp, "w").write(str(srv.server_address[1])); os.replace(tmp, port_file)
    srv.serve_forever()


class Client:
    """Agent/driver side. Each call opens a connection; timeout_s bounds the wait for a reply."""

    def __init__(self, port, timeout_s=30.0):
        self.port, self.timeout_s = port, timeout_s

    def _send(self, req, on_sent=None):
        s = socket.create_connection(("127.0.0.1", self.port), timeout=self.timeout_s)
        try:
            s.sendall((json.dumps(req) + "\n").encode())
            if on_sent:
                on_sent()                           # fault hook: the request has left the client (P2/P3 points)
            buf = b""
            while not buf.endswith(b"\n"):
                chunk = s.recv(65536)
                if not chunk:
                    raise ConnectionError("server closed")
                buf += chunk
            return json.loads(buf)
        finally:
            s.close()

    def call(self, tool, args, key=None, on_sent=None):
        return self._send({"op": "call", "tool": tool, "args": args, "key": key}, on_sent)

    def lookup(self, key):
        return self._send({"op": "lookup", "key": key})

    def configure(self, **cfg):
        return self._send({"op": "configure", "cfg": cfg})

    def ping(self):
        return self._send({"op": "ping"})

    def expire_keys(self):
        return self._send({"op": "expire_keys"})


if __name__ == "__main__":
    serve(sys.argv[1], sys.argv[2])
