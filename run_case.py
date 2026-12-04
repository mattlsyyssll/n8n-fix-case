"""Runs the lead workflow in a local n8n against local stand-in services, at three stages, with the same 10 leads.
Writes run-before.log, run-step1.log, run-after.log, output.txt, run-summary.json and result.html.
Usage:  python3 run_case.py      (n8n must answer on http://127.0.0.1:5678; see README.md for the docker command)
Exit code 0 = finished, 1 = a problem the message explains.
"""
import json, os, socket, sys, threading, time, urllib.request, urllib.error
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mock_services
from n8n_client import N8N, N8NError

MOCK_HOST = os.environ.get("MOCK_HOST", "127.0.0.1")   # Linux without Docker Desktop needs MOCK_HOST=0.0.0.0
MOCK_PORT = 8780        # the workflow files call http://host.docker.internal:8780
EXPIRED, VALID = "Bearer EXPIRED-TOKEN-NOT-REAL", mock_services.VALID_AUTH
FINAL = ("success", "error", "crashed", "canceled", "failed")


def load_leads():
    with open(os.path.join(HERE, "leads.json")) as f:
        return json.load(f)


def post_lead(base, lead, wait_for_webhook=15, timeout=15):
    """POST one lead; returns the HTTP status, or None when n8n did not answer within `timeout` seconds (an occasional
    n8n 2.49.9 stall: the run starts later, so it counts as pending and finished_executions waits for it).
    A 404 right after activation means n8n has not registered the webhook yet: retry for a while."""
    end = time.time() + wait_for_webhook
    while True:
        r = urllib.request.Request(base + "/webhook/lead-form", json.dumps(lead).encode(), {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(r, timeout=timeout) as resp:
                return resp.status
        except (socket.timeout, TimeoutError):
            return None
        except urllib.error.HTTPError as e:
            if e.code == 404 and time.time() < end:
                time.sleep(0.5)
                continue
            return e.code
        except urllib.error.URLError as e:
            if isinstance(e.reason, (socket.timeout, TimeoutError)):
                return None
            raise


def finished_executions(n8n, known_ids, expected, timeout=180):
    start = time.time()
    end, said = start + timeout, False
    while True:
        ex = [e for e in n8n.executions() if e["id"] not in known_ids]
        if len(ex) >= expected and all(e["status"] in FINAL for e in ex):
            return ex
        if time.time() >= end:
            raise N8NError(f"n8n recorded {len(ex)} finished runs of the {expected} expected within {timeout} s; "
                           "nothing was written, run python3 run_case.py again.")
        if not said and time.time() - start >= 5:
            print("n8n is slow to start a run; waiting", flush=True)
            said = True
        time.sleep(0.5)


def run_stage(n8n, leads, label, wf_file, token):
    with open(os.path.join(HERE, wf_file)) as f:
        wf = json.load(f)
    mock_services.reset()
    cred = n8n.set_credential("Enrichment service token", token)
    n8n.replace_workflow(wf, cred)
    known = {e["id"] for e in n8n.executions()}
    log, codes = [f"stage: {label}   workflow: {wf_file}   leads sent: {len(leads)}"], []
    for lead in leads:
        t0 = time.time()
        code = post_lead(n8n.base, lead)
        codes.append(code)
        shown = "no answer yet (n8n slow, run still pending)" if code is None else f"HTTP {code}"
        log.append(f"{time.strftime('%H:%M:%S')} POST /webhook/lead-form {lead['name']} -> {shown} ({int((time.time()-t0)*1000)} ms)")
    ex = finished_executions(n8n, known, len(leads))
    with mock_services.LOCK:
        st = json.loads(json.dumps(mock_services.STATE))
    calls = st["enrich_ok"] + st["enrich_401"] + st["crm_calls"] + len(st["notices"])
    if calls == 0 and all(e["status"] != "success" for e in ex):
        raise N8NError(f"n8n could not reach the stand-in services on port {MOCK_PORT}; "
                       f"on Linux without Docker Desktop run MOCK_HOST=0.0.0.0 python3 run_case.py")
    res = {"label": label, "sent": len(leads), "stored": len(st["contacts"]),
           "notified_new": sum(t.startswith("New lead") for t in st["notices"]),
           "notified_no_email": sum(t.startswith("Lead without email") for t in st["notices"]),
           "enrich_ok": st["enrich_ok"], "enrich_401": st["enrich_401"], "crm_429": st["crm_429"],
           "unknown_company": sum(c["company"] in ("unknown", "") for c in st["contacts"]),
           "exec_success": sum(e["status"] == "success" for e in ex), "exec_error": sum(e["status"] != "success" for e in ex),
           "webhook_codes": sorted({c for c in codes if c is not None})}
    log += [f"n8n executions: {res['exec_success']} success, {res['exec_error']} error",
            f"enrichment service: {res['enrich_ok']} ok, {res['enrich_401']} answered 401",
            f"CRM store: {res['stored']} contacts saved, {res['crm_429']} calls answered 429",
            f"team notices: {res['notified_new']} 'New lead', {res['notified_no_email']} 'Lead without email'",
            f"RESULT {label}: {res['stored']} of {res['sent']} leads in the CRM"]
    return res, log


def table(b, m, a, version):
    rows = [("leads sent to the webhook", "sent"), ("leads saved in the CRM", "stored"), ("team notice: New lead", "notified_new"),
            ("team notice: Lead without email", "notified_no_email"), ("enrichment calls ok", "enrich_ok"),
            ("enrichment calls refused (401)", "enrich_401"), ("CRM calls refused (429), retried", "crm_429"),
            ("n8n runs: success", "exec_success"), ("n8n runs: error", "exec_error")]
    lines = [f"n8n lead form workflow, run in n8n {version} against local stand-in services, same 10 leads", "",
             f"{'':<34}{'before':>8}{'step 1':>8}{'after':>8}"]
    lines += [f"{t:<34}{b[k]:>8}{m[k]:>8}{a[k]:>8}" for t, k in rows]
    lines += ["", f"step before: {b['stored']} of {b['sent']} leads reached the CRM",
              f"step 1 only (field fixed, token still expired): {m['stored']} of {m['sent']}",
              f"step after: {a['stored']} of {a['sent']} leads reached the CRM"]
    return lines


def write(name, text):
    with open(os.path.join(HERE, name), "w") as f:
        f.write(text)


def main():
    try:
        srv = mock_services.make_server(MOCK_PORT, MOCK_HOST)
    except OSError as e:
        sys.exit(f"ERROR: cannot listen on port {MOCK_PORT} ({e}). Another run may still be going; "
                 f"find it with:  lsof -i :{MOCK_PORT}")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        n8n = N8N()
        print(f"waiting for n8n at {n8n.base} ...")
        n8n.login()
        print(f"n8n {n8n.version} ready, running 3 stages x 10 leads")
        leads = load_leads()
        b, lb = run_stage(n8n, leads, "before", "workflow-before.json", EXPIRED)
        m, lm = run_stage(n8n, leads, "step1", "workflow-step1-field-only.json", EXPIRED)
        a, la = run_stage(n8n, leads, "after", "workflow-after.json", VALID)
    except (N8NError, OSError) as e:
        sys.exit(f"ERROR: {e}")
    finally:
        srv.shutdown()
        srv.server_close()
    # write the files only when all three stages finished, so a failed run never leaves a mix of old and new
    for label, log in (("before", lb), ("step1", lm), ("after", la)):
        write(f"run-{label}.log", "\n".join(log) + "\n")
    lines = table(b, m, a, n8n.version)
    write("output.txt", "\n".join(lines) + "\n")
    print("\n".join(lines))
    write("run-summary.json", json.dumps({"n8n_version": n8n.version, "before": b, "step1": m, "after": a}, indent=1) + "\n")
    import build_result
    build_result.main(["build_result.py"])


if __name__ == "__main__":
    main()
