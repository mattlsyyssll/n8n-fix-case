"""Local stand-ins for the three services the workflow calls: enrichment, a CRM-like store, a team notifier.
Run: python3 mock_services.py [port]    (default 8780)
Faults, counted by calls so every run gives the same numbers:
  /enrich        401 unless the header is "Bearer VALID-TOKEN-NOT-REAL"
  /crm/contacts  429 on every 4th call (the next call succeeds), 422 if email is empty
  /notify        always 200
GET /state shows what each service received; POST /reset clears it.
It listens on 127.0.0.1 only. On Linux without Docker Desktop the container cannot reach that address: start it with
MOCK_HOST=0.0.0.0 (all interfaces) and stop it when you are done.
"""
import errno, json, os, socket, sys, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

VALID_AUTH = "Bearer VALID-TOKEN-NOT-REAL"
LOCK = threading.Lock()
STATE = {}


def reset():
    STATE.clear()
    STATE.update(enrich_ok=0, enrich_401=0, crm_calls=0, crm_429=0, crm_422=0, contacts=[], notices=[])


def enrich_company(email):
    dom = str(email).split("@")[-1].split(".")[0]
    return "" if dom in ("gmail", "outlook") else dom.replace("-", " ").title()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.path != "/state":
            return self._send(404, {"error": "not found"})
        with LOCK:
            self._send(200, STATE)

    def do_POST(self):
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            if not isinstance(body, dict):
                raise ValueError("body must be a JSON object")
        except ValueError as e:
            return self._send(400, {"error": f"bad request: {e}"})
        with LOCK:
            if self.path == "/reset":
                reset()
                return self._send(200, {"ok": True})
            if self.path == "/enrich":
                if self.headers.get("Authorization") != VALID_AUTH:
                    STATE["enrich_401"] += 1
                    return self._send(401, {"error": "token expired"})
                STATE["enrich_ok"] += 1
                return self._send(200, {"company": enrich_company(body.get("email", "")), "size": 25})
            if self.path == "/crm/contacts":
                STATE["crm_calls"] += 1
                if STATE["crm_calls"] % 4 == 0:
                    STATE["crm_429"] += 1
                    return self._send(429, {"error": "rate limit"})
                if not body.get("email"):
                    STATE["crm_422"] += 1
                    return self._send(422, {"error": "email is required"})
                STATE["contacts"].append(body)
                return self._send(200, {"id": len(STATE["contacts"])})
            if self.path == "/notify":
                STATE["notices"].append(body.get("text", ""))
                return self._send(200, {"ok": True})
            self._send(404, {})


class Server(ThreadingHTTPServer):
    allow_reuse_address = True        # lets a quick re-run bind while the last run's connections sit in TIME_WAIT


def in_use(host, port):
    """True when something already accepts connections there. Checked first because address reuse alone
    can let a second server share a busy port on some systems."""
    try:
        with socket.create_connection(("127.0.0.1" if host in ("0.0.0.0", "") else host, port), timeout=1):
            return True
    except OSError:
        return False


def make_server(port=8780, host="127.0.0.1"):
    if port and in_use(host, port):
        raise OSError(errno.EADDRINUSE, "Address already in use")
    reset()
    return Server((host, port), Handler)


if __name__ == "__main__":
    srv = make_server(int(sys.argv[1]) if len(sys.argv) > 1 else 8780, os.environ.get("MOCK_HOST", "127.0.0.1"))
    srv.serve_forever()
