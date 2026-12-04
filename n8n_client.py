"""Minimal client for a local n8n (the internal REST calls the editor uses). Local demo only: owner login on localhost.

It only touches what this case creates: the three workflows named in WORKFLOW_NAMES and the credential named
"Enrichment service token". Anything else in the n8n instance is left alone.
"""
import json, os, time, urllib.error, urllib.request
from http.cookies import SimpleCookie

WORKFLOW_NAMES = ("Lead form to CRM (broken)", "Lead form to CRM (field fixed only)", "Lead form to CRM (fixed)")
CREDENTIAL_NAME = "Enrichment service token"
RUN_CMD = "docker run -d --name n8n-case -p 127.0.0.1:5678:5678 --add-host=host.docker.internal:host-gateway n8nio/n8n:2.49.9"
START_HINT = f"Start it with: {RUN_CMD} (if Docker cannot connect to the daemon, start Docker Desktop first)"
ALT_RUN_CMD = RUN_CMD.replace("--name n8n-case ", "--name n8n-case-demo ").replace("127.0.0.1:5678:5678", "127.0.0.1:5679:5678")
ALT_HINT = f"or leave yours and run a second one: {ALT_RUN_CMD} then N8N_URL=http://127.0.0.1:5679 python3 run_case.py"
FRESH_HINT = f"Use a fresh container: docker rm -f n8n-case; {RUN_CMD} ({ALT_HINT})"


class N8NError(RuntimeError):
    """A problem with n8n that the person running the case can fix. The message says what to do."""


class N8N:
    def __init__(self, base=None, email="demo-owner@local.invalid", password="Local-Demo-Only-12345"):
        self.base = (base or os.environ.get("N8N_URL") or "http://127.0.0.1:5678").rstrip("/")
        self.cookies = {}          # kept by hand: n8n marks its login cookie Secure, which a plain-http cookie jar drops
        self.email, self.password = email, password
        self.version = None

    def req(self, method, path, obj=None):
        data = json.dumps(obj).encode() if obj is not None else None
        headers = {"Content-Type": "application/json"}
        if self.cookies:
            headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
        r = urllib.request.Request(self.base + path, data, headers, method=method)
        try:
            with urllib.request.urlopen(r, timeout=60) as resp:
                self._keep_cookies(resp)
                raw = resp.read()
                return resp.status, self._json(raw)
        except urllib.error.HTTPError as e:
            self._keep_cookies(e)
            return e.code, self._json(e.read())

    @staticmethod
    def _json(raw):
        """n8n answers with plain text or HTML while it starts up, so a body that is not JSON is not an error here."""
        if not raw:
            return {}
        try:
            body = json.loads(raw)
            return body if isinstance(body, dict) else {"raw": body}
        except ValueError:
            return {"raw": raw[:200].decode(errors="replace")}

    def _keep_cookies(self, resp):
        for line in resp.headers.get_all("Set-Cookie") or []:
            jar = SimpleCookie()
            jar.load(line)
            for k, m in jar.items():
                if m.value:
                    self.cookies[k] = m.value
                else:
                    self.cookies.pop(k, None)

    def wait_ready(self, seconds=120, refused_limit=10):
        """Wait until n8n answers. Nothing listening (connection refused) for refused_limit seconds is a missing
        container, not a slow start, so that fails early. A booting n8n answers oddly or resets, and is waited for."""
        start = time.time()
        end, reached, last, refused_since, next_note = start + seconds, False, None, None, start + 5
        n8n_seen, first_other = False, None
        while True:
            try:
                code, body = self.req("GET", "/rest/settings")
                reached, last, refused_since = True, code, None
                n8n_seen = n8n_seen or "data" in body or "n8n" in str(body.get("raw", "")).lower()
                first_other = None if n8n_seen else (first_other or time.time())
                if first_other and time.time() - first_other >= 12:
                    raise N8NError(self._not_n8n(last))
                if code == 200 and "data" in body:      # while starting, n8n can answer 200 with a plain-text page
                    return
            except (urllib.error.URLError, OSError) as e:
                refused = isinstance(getattr(e, "reason", e), ConnectionRefusedError)
                refused_since = (refused_since or time.time()) if refused else None
                if refused_since and not reached and time.time() - refused_since >= refused_limit:
                    raise N8NError(f"No n8n at {self.base} (connection refused). {START_HINT}")
            now = time.time()
            if now >= end:
                break
            if now >= next_note:
                what = "n8n is starting, waiting" if n8n_seen else "still waiting for n8n"
                print(f"{what} ({int(now - start)} s) ...", flush=True)
                next_note = now + 5
            time.sleep(2)
        if reached and not n8n_seen:
            raise N8NError(self._not_n8n(last))
        if reached:
            raise N8NError(f"n8n at {self.base} answered but did not become ready in {seconds} s (last status {last}). "
                           "Look at `docker logs n8n-case`.")
        raise N8NError(f"No n8n at {self.base} after {seconds} s. {START_HINT}")

    def _not_n8n(self, status):
        return (f"Something answers at {self.base} (status {status}) but it does not look like n8n: another program holds that port. "
                f"Free the port, {ALT_HINT}")

    def login(self):
        self.wait_ready(int(os.environ.get("N8N_WAIT_SECONDS", "120")))
        creds = {"emailOrLdapLoginId": self.email, "password": self.password}
        code, body = self.req("POST", "/rest/login", creds)
        end, said = time.time() + 75, False
        while code == 429 and time.time() < end:      # n8n limits logins per minute; a quick re-run has to wait
            if not said:
                print("n8n limits logins per minute; waiting ...")
                said = True
            time.sleep(10)
            code, body = self.req("POST", "/rest/login", creds)
        if code == 401:           # fresh instance: create the owner first
            scode, _ = self.req("POST", "/rest/owner/setup", {"email": self.email, "firstName": "Demo", "lastName": "Owner",
                                                               "password": self.password})
            if scode != 200:
                raise N8NError(f"This n8n already has an owner other than the demo login. {FRESH_HINT}")
            code, body = self.req("POST", "/rest/login", creds)
        if code == 429:
            raise N8NError("n8n is still limiting logins (HTTP 429); wait a minute and run again.")
        if code != 200:
            raise N8NError(f"n8n login failed (HTTP {code}): {body}; wait a minute and run again.")
        code, body = self.req("GET", "/rest/settings")      # the version is only listed once logged in
        self.version = (body.get("data") or {}).get("versionCli") if code == 200 else None

    def _check(self, what, code, body, ok=(200,)):
        if code not in ok:
            raise N8NError(f"n8n refused to {what} (HTTP {code}): {body}")

    def set_credential(self, name, header_value):
        code, body = self.req("GET", "/rest/credentials")
        self._check("list credentials", code, body)
        for c in body.get("data", []):
            if c["name"] == name:
                self._check("delete the old credential", *self.req("DELETE", f"/rest/credentials/{c['id']}"))
        code, body = self.req("POST", "/rest/credentials", {"name": name, "type": "httpHeaderAuth",
                                                           "data": {"name": "Authorization", "value": header_value}})
        self._check("create the credential", code, body)
        return body["data"]["id"]

    def replace_workflow(self, wf, cred_id):
        code, body = self.req("GET", "/rest/workflows")
        self._check("list workflows", code, body)
        for w in body.get("data", []):
            if w.get("name") in WORKFLOW_NAMES:
                self._delete_workflow(w)
        wf = json.loads(json.dumps(wf).replace("lead-enrich-cred", cred_id))
        code, body = self.req("POST", "/rest/workflows", {**wf, "active": False})
        self._check("import the workflow", code, body)
        w = body["data"]
        code, body = self.req("POST", f"/rest/workflows/{w['id']}/activate", {"versionId": w["versionId"]})
        self._check("activate the workflow", code, body)
        return w["id"]

    def _retry_while_busy(self, what, method, path, obj=None, seconds=20):
        """Deactivation finishes in the background; n8n answers 409 until it is done, so retry."""
        end = time.time() + seconds
        while True:
            code, body = self.req(method, path, obj)
            if code != 409 or time.time() >= end:
                return self._check(what, code, body)
            time.sleep(0.5)

    def _delete_workflow(self, w):
        """n8n 2.x wants a workflow deactivated, then archived, before it can be deleted."""
        wid = w["id"]
        if w.get("active"):
            self._retry_while_busy("deactivate the old workflow", "POST", f"/rest/workflows/{wid}/deactivate", {"versionId": w.get("versionId")})
        if not w.get("isArchived"):
            code, body = self.req("GET", f"/rest/workflows/{wid}")
            self._check("read the old workflow", code, body)
            self._retry_while_busy("archive the old workflow", "POST", f"/rest/workflows/{wid}/archive", {"versionId": body["data"]["versionId"]})
        self._retry_while_busy("delete the old workflow", "DELETE", f"/rest/workflows/{wid}")

    def executions(self):
        code, body = self.req("GET", "/rest/executions?limit=100")
        self._check("list executions", code, body)
        return body.get("data", {}).get("results", [])
