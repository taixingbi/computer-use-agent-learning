"""Wiring test only: a fake VM Control API and a fake model endpoint.

The official runner, Qwen agent, bundle builder and judge run unmodified against these.
It tests the plumbing on a host without the VM. It is not a benchmark and yields no score.
usage: stub.py IMAGE.png LOG.jsonl     (VM API on 43000, model on 43900)
"""
import json, sys, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

IMG, LOG = open(sys.argv[1], "rb").read(), sys.argv[2]
CALL = "<tool_call>\n<function=%s>\n%s</function>\n</tool_call>"
PAR = "<parameter=%s>\n%s\n</parameter>\n"
AGENT = [CALL % ("computer_use", PAR % ("action", "left_click") + PAR % ("coordinate", "[500, 500]")),
         CALL % ("bash", PAR % ("command", "ls ~/Documents")),
         CALL % ("computer_use", PAR % ("action", "terminate") + PAR % ("status", "success"))]
turn = [0]


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def send(self, body, kind="application/json"):
        body = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(200); self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

    def do_GET(self):
        self.send(IMG, "image/png") if self.path == "/screenshot" else self.send({"status": "ok"})

    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/execute":
            c = req["command"]; c = c if isinstance(c, str) else " ".join(c)
            log(kind="execute", shell=req["shell"], command=c[-160:])
            return self.send({"returncode": 0, "error": "",
                              "output": "1" if c.startswith("sqlite3") else "OK"})
        parts = [p for m in req["messages"] for p in
                 ([{"type": "text", "text": m["content"]}] if isinstance(m["content"], str) else m["content"])]
        judge = "expert evaluator" in str(req["messages"][0]["content"])
        log(kind="judge" if judge else "agent", images=sum(p["type"] == "image_url" for p in parts),
            chars=sum(len(p.get("text", "")) for p in parts),
            params={k: v for k, v in req.items() if k != "messages"})
        text = 'Thoughts: stub\nStatus: "failure"' if judge else AGENT[min(turn[0], 2)]
        turn[0] += not judge
        self.send({"id": "x", "object": "chat.completion", "created": 0, "model": "stub", "choices": [
            {"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": text}}]})


def log(**row):
    with open(LOG, "a") as f: f.write(json.dumps(row) + "\n")


if __name__ == "__main__":
    s = [ThreadingHTTPServer(("127.0.0.1", p), H) for p in (43000, 43900)]
    threading.Thread(target=s[0].serve_forever, daemon=True).start(); s[1].serve_forever()
