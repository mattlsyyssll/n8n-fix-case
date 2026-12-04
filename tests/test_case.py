import json, os, socket, sys, threading, unittest, urllib.request, urllib.error
from unittest import mock
from http.server import BaseHTTPRequestHandler, HTTPServer
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
import mock_services


def read(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as f:
        return f.read()


def load(name):
    return json.loads(read(name))


def nodes(wf):
    return {n["name"]: n for n in wf["nodes"]}


class MockServiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = mock_services.make_server(0, "127.0.0.1")
        cls.base = f"http://127.0.0.1:{cls.srv.server_port}"
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def post(self, path, obj, auth=None):
        h = {"Content-Type": "application/json"}
        if auth:
            h["Authorization"] = auth
        r = urllib.request.Request(self.base + path, json.dumps(obj).encode(), h)
        try:
            with urllib.request.urlopen(r) as resp:
                return resp.status
        except urllib.error.HTTPError as e:
            e.close()
            return e.code

    def setUp(self):
        self.post("/reset", {})

    def test_enrich_refuses_a_wrong_token_and_accepts_the_right_one(self):
        self.assertEqual(self.post("/enrich", {"email": "a@b.test"}, "Bearer EXPIRED-TOKEN-NOT-REAL"), 401)
        self.assertEqual(self.post("/enrich", {"email": "a@b.test"}, mock_services.VALID_AUTH), 200)

    def test_crm_rate_limits_every_fourth_call_and_the_next_call_works(self):
        codes = [self.post("/crm/contacts", {"email": "x@y.test"}) for _ in range(5)]
        self.assertEqual(codes, [200, 200, 200, 429, 200])

    def test_crm_refuses_an_empty_email(self):
        self.assertEqual(self.post("/crm/contacts", {"email": ""}), 422)

    def test_a_malformed_body_gets_400_not_a_dropped_connection(self):
        r = urllib.request.Request(self.base + "/enrich", b"{not json", {"Content-Type": "application/json"})
        with self.assertRaises(urllib.error.HTTPError) as cm:
            urllib.request.urlopen(r)
        cm.exception.close()
        self.assertEqual(cm.exception.code, 400)
        self.assertEqual(self.post("/notify", [1, 2]), 400)

    def test_state_is_readable_and_other_get_paths_are_404(self):
        with urllib.request.urlopen(self.base + "/state") as r:
            self.assertEqual(r.status, 200)
        with self.assertRaises(urllib.error.HTTPError) as cm:
            urllib.request.urlopen(self.base + "/nothing")
        cm.exception.close()
        self.assertEqual(cm.exception.code, 404)


class WorkflowFileTests(unittest.TestCase):
    def test_before_reads_the_old_field_and_after_reads_the_new_one(self):
        before = nodes(load("workflow-before.json"))["Has email?"]["parameters"]["conditions"]["conditions"][0]["leftValue"]
        after = nodes(load("workflow-after.json"))["Has email?"]["parameters"]["conditions"]["conditions"][0]["leftValue"]
        self.assertNotIn("email_address", before)
        self.assertIn("email_address", after)

    def test_after_retries_the_crm_call_and_keeps_going_when_enrichment_fails(self):
        n = nodes(load("workflow-after.json"))
        self.assertTrue(n["Store in CRM"].get("retryOnFail"))
        self.assertEqual(n["Enrich company"].get("onError"), "continueRegularOutput")
        b = nodes(load("workflow-before.json"))
        self.assertFalse(b["Store in CRM"].get("retryOnFail"))

    def test_connections_point_at_existing_nodes(self):
        for fn in ("workflow-before.json", "workflow-step1-field-only.json", "workflow-after.json"):
            wf = load(fn)
            names = set(nodes(wf))
            for src, outs in wf["connections"].items():
                self.assertIn(src, names)
                for branch in outs["main"]:
                    for link in branch:
                        self.assertIn(link["node"], names)

    def test_workflow_files_hold_no_secret_values(self):
        for fn in ("workflow-before.json", "workflow-step1-field-only.json", "workflow-after.json"):
            text = read(fn)
            self.assertNotIn("Bearer", text)
            self.assertNotIn("TOKEN", text)

    def test_builder_output_matches_the_saved_files(self):
        import build_workflows
        self.assertEqual(build_workflows.build(False), load("workflow-before.json"))
        self.assertEqual(build_workflows.build(False, True), load("workflow-step1-field-only.json"))
        self.assertEqual(build_workflows.build(True), load("workflow-after.json"))


class ClientTests(unittest.TestCase):
    def serve(self, handler):
        srv = HTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return f"http://127.0.0.1:{srv.server_port}"

    def test_login_cookie_marked_secure_is_still_sent_over_plain_http(self):
        seen = []

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                self.send_response(200)
                self.send_header("Set-Cookie", "n8n-auth=abc123; Path=/; HttpOnly; Secure; SameSite=Lax")
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"{}")

            def do_GET(self):
                seen.append(self.headers.get("Cookie"))
                self.send_response(200)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"{}")

        import n8n_client
        c = n8n_client.N8N(self.serve(H))
        c.req("POST", "/rest/login", {})
        c.req("GET", "/rest/credentials")
        self.assertEqual(seen, ["n8n-auth=abc123"])

    def test_replace_workflow_leaves_other_workflows_alone(self):
        import n8n_client
        calls = []

        class Fake(n8n_client.N8N):
            def req(self, method, path, obj=None):
                calls.append((method, path))
                if (method, path) == ("GET", "/rest/workflows"):
                    return 200, {"data": [{"id": "mine", "name": "Lead form to CRM (broken)", "active": False, "isArchived": True},
                                          {"id": "other", "name": "Someone else's workflow", "active": True},
                                          {"id": "lookalike", "name": "Lead form to CRM (my own copy)", "active": True}]}
                if method == "POST" and path == "/rest/workflows":
                    return 200, {"data": {"id": "new", "versionId": "v"}}
                return 200, {"data": {}}

        Fake().replace_workflow({"name": "Lead form to CRM (fixed)", "nodes": []}, "cred1")
        touched = {p for _, p in calls}
        self.assertIn("/rest/workflows/mine", touched)
        self.assertFalse(any("other" in p or "lookalike" in p for p in touched))
        self.assertEqual([p for m, p in calls if m == "POST" and p.endswith("/deactivate")], [])

    def test_wait_ready_waits_through_a_starting_up_page_that_is_not_json(self):
        import n8n_client
        hits = []

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                hits.append(1)
                body = b"n8n is starting up" if len(hits) < 3 else b'{"data": {"versionCli": "9.9.9"}}'
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        with mock.patch.object(n8n_client.time, "sleep"):
            n8n_client.N8N(self.serve(H)).wait_ready(30)
        self.assertEqual(len(hits), 3)

    def test_wait_ready_says_what_to_do_when_nothing_listens(self):
        import n8n_client
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        with self.assertRaises(n8n_client.N8NError) as cm:
            n8n_client.N8N(f"http://127.0.0.1:{port}").wait_ready(0)
        self.assertIn("docker run", str(cm.exception))
        self.assertNotIn("\n", str(cm.exception))

    def test_post_lead_retries_a_404_until_the_webhook_is_registered(self):
        import run_case
        hits = []

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                hits.append(1)
                self.send_response(404 if len(hits) < 3 else 200)
                self.send_header("Content-Length", "0")
                self.end_headers()

        self.assertEqual(run_case.post_lead(self.serve(H), {"name": "x"}), 200)
        self.assertEqual(len(hits), 3)

    def test_run_case_stops_with_a_clear_message_when_port_8780_is_taken(self):
        import run_case
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        s.listen()
        old, run_case.MOCK_PORT = run_case.MOCK_PORT, s.getsockname()[1]
        try:
            with self.assertRaises(SystemExit) as cm:
                run_case.main()
        finally:
            run_case.MOCK_PORT = old
            s.close()
        self.assertIn("cannot listen on port", str(cm.exception))


def scripted(answers):
    import n8n_client

    class C(n8n_client.N8N):
        def wait_ready(self, *a, **k):
            pass

        def req(self, method, path, obj=None):
            c.calls.append((method, path))
            return c.answers.pop(0)
    c = C()
    c.answers, c.calls = list(answers), []
    return c


class LoginFlowTests(unittest.TestCase):
    def test_fresh_instance_creates_the_owner_then_logs_in_and_reads_the_version(self):
        c = scripted([(401, {}), (200, {}), (200, {}), (200, {"data": {"versionCli": "9.9.9"}})])
        c.login()
        self.assertEqual([p for _, p in c.calls], ["/rest/login", "/rest/owner/setup", "/rest/login", "/rest/settings"])
        self.assertEqual(c.version, "9.9.9")

    def test_existing_owner_logs_in_without_setup(self):
        c = scripted([(200, {}), (200, {"data": {"versionCli": "1.2.3"}})])
        c.login()
        self.assertNotIn("/rest/owner/setup", [p for _, p in c.calls])

    def test_a_different_owner_stops_with_the_fresh_container_hint(self):
        import n8n_client
        c = scripted([(401, {}), (400, {"message": "already set up"})])
        with self.assertRaises(n8n_client.N8NError) as cm:
            c.login()
        self.assertIn("docker rm -f n8n-case", str(cm.exception))

    def test_login_limit_waits_and_tries_again(self):
        import n8n_client
        c = scripted([(429, {}), (429, {}), (200, {}), (200, {"data": {"versionCli": "1"}})])
        with mock.patch.object(n8n_client.time, "sleep") as sl, mock.patch("builtins.print"):
            c.login()
        self.assertEqual(sl.call_count, 2)

    def test_login_limit_that_never_lifts_is_reported(self):
        import n8n_client
        c = scripted([(429, {})] * 20)
        times = iter([0, 0, 100, 100, 100, 100])
        with mock.patch.object(n8n_client.time, "sleep"), mock.patch.object(n8n_client.time, "time", side_effect=lambda: next(times, 100)), \
                mock.patch("builtins.print"):
            with self.assertRaises(n8n_client.N8NError) as cm:
                c.login()
        self.assertIn("429", str(cm.exception))

    def test_connection_refused_fails_fast_with_one_line(self):
        import n8n_client
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        clock = iter(range(0, 1000, 6))
        with mock.patch.object(n8n_client.time, "sleep"), mock.patch.object(n8n_client.time, "time", side_effect=lambda: next(clock)), \
                mock.patch("builtins.print"):
            with self.assertRaises(n8n_client.N8NError) as cm:
                n8n_client.N8N(f"http://127.0.0.1:{port}").wait_ready(120)
        self.assertIn("connection refused", str(cm.exception))
        self.assertNotIn("\n", str(cm.exception))


class StageTests(unittest.TestCase):
    def test_run_wait_times_out_with_a_clear_error(self):
        import n8n_client, run_case

        class N:
            def executions(self):
                return [{"id": 1, "status": "success"}]
        with self.assertRaises(n8n_client.N8NError) as cm:
            run_case.finished_executions(N(), set(), 3, timeout=0)
        self.assertIn("1 finished runs of the 3 expected", str(cm.exception))

    def test_run_wait_ignores_runs_that_are_still_going(self):
        import n8n_client, run_case

        class N:
            def executions(self):
                return [{"id": 1, "status": "running"}]
        with self.assertRaises(n8n_client.N8NError):
            run_case.finished_executions(N(), set(), 1, timeout=0)

    def test_stage_counts_come_from_what_the_services_received(self):
        import run_case

        class N:
            base = "http://x"
            def set_credential(self, *a):
                return "c"
            def replace_workflow(self, *a):
                return "w"
            def executions(self):
                return [{"id": i, "status": "success" if i < 3 else "error"} for i in range(5)] if self.sent else []
        n = N()
        n.sent = False

        def fake_post(base, lead):
            n.sent = True
            with mock_services.LOCK:
                mock_services.STATE["contacts"].append({"company": "unknown" if lead["name"] == "b" else "acme"})
                mock_services.STATE["notices"].append("New lead " + lead["name"])
                mock_services.STATE["crm_429"] += 1
            return 200
        leads = [{"name": n_} for n_ in "abcde"]
        with mock.patch.object(run_case, "post_lead", fake_post):
            res, log = run_case.run_stage(n, leads, "after", "workflow-after.json", run_case.VALID)
        self.assertEqual((res["sent"], res["stored"], res["notified_new"], res["crm_429"], res["unknown_company"]), (5, 5, 5, 5, 1))
        self.assertEqual((res["exec_success"], res["exec_error"]), (3, 2))
        self.assertIn("RESULT after: 5 of 5 leads in the CRM", log[-1])


class WorkflowBuilderTests(unittest.TestCase):
    def test_enrichment_body_is_built_with_json_stringify(self):
        for fn in ("workflow-before.json", "workflow-step1-field-only.json", "workflow-after.json"):
            body = nodes(load(fn))["Enrich company"]["parameters"]["jsonBody"]
            self.assertTrue(body.startswith("={{ JSON.stringify("), fn)

    def test_workflow_names_match_what_the_client_cleans_up(self):
        import build_workflows, n8n_client
        names = {build_workflows.build(f, o)["name"] for f, o in ((False, False), (False, True), (True, False))}
        self.assertEqual(names, set(n8n_client.WORKFLOW_NAMES))

    def test_mock_port_in_use_is_reported_not_shared(self):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        s.listen()
        try:
            with self.assertRaises(OSError):
                mock_services.make_server(s.getsockname()[1])
        finally:
            s.close()

    def test_a_quick_restart_on_the_same_port_works(self):
        first = mock_services.make_server(0)
        port = first.server_address[1]
        threading.Thread(target=first.serve_forever, daemon=True).start()
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/state") as r:
            r.read()
        first.shutdown()
        first.server_close()
        again = mock_services.make_server(port)
        again.server_close()

    def test_mock_listens_on_loopback_by_default(self):
        srv = mock_services.make_server(0)
        try:
            self.assertEqual(srv.server_address[0], "127.0.0.1")
        finally:
            srv.server_close()


class UnreachableStandInTests(unittest.TestCase):
    class N:
        base = "http://x"
        def __init__(self, statuses):
            self.statuses, self.sent = statuses, False
        def set_credential(self, *a):
            return "c"
        def replace_workflow(self, *a):
            return "w"
        def executions(self):
            return [{"id": i, "status": s} for i, s in enumerate(self.statuses)] if self.sent else []

    def run_with(self, statuses, calls):
        import run_case
        n = self.N(statuses)

        def fake_post(base, lead):
            n.sent = True
            with mock_services.LOCK:
                for _ in range(calls):
                    mock_services.STATE["notices"].append("Lead without email x")
            return 200
        with mock.patch.object(run_case, "post_lead", fake_post):
            return run_case.run_stage(n, [{"name": "a"}, {"name": "b"}], "before", "workflow-before.json", run_case.EXPIRED)

    def test_every_run_failing_with_no_calls_received_says_the_services_were_unreachable(self):
        import n8n_client
        with self.assertRaises(n8n_client.N8NError) as cm:
            self.run_with(["error", "error"], 0)
        self.assertIn("could not reach the stand-in services on port 8780", str(cm.exception))
        self.assertIn("MOCK_HOST=0.0.0.0", str(cm.exception))

    def test_failing_runs_that_did_reach_the_services_are_a_real_result(self):
        res, _ = self.run_with(["error", "error"], 1)
        self.assertEqual(res["exec_error"], 2)

    def test_no_files_are_written_unless_every_stage_succeeds(self):
        import tempfile, run_case, n8n_client
        calls = []

        class FakeN8N:
            base, version = "http://x", "1.0"
            def login(self):
                pass

        def stage(n, leads, label, wf, token):
            calls.append(label)
            if label == "after":
                raise n8n_client.N8NError("boom")
            return ({"label": label, "sent": 1, "stored": 0, "notified_new": 0, "notified_no_email": 0, "enrich_ok": 0,
                     "enrich_401": 0, "crm_429": 0, "unknown_company": 0, "exec_success": 1, "exec_error": 0}, ["log"])
        with tempfile.TemporaryDirectory() as d, mock.patch.object(run_case, "HERE", d), mock.patch.object(run_case, "N8N", FakeN8N), \
                mock.patch.object(run_case, "run_stage", stage), mock.patch.object(run_case, "MOCK_PORT", 0), \
                mock.patch.object(run_case, "load_leads", lambda: [{}]), mock.patch("builtins.print"):
            with self.assertRaises(SystemExit) as cm:
                run_case.main()
            self.assertEqual(os.listdir(d), [])
        self.assertIn("boom", str(cm.exception))
        self.assertEqual(calls, ["before", "step1", "after"])

    def test_something_that_is_not_n8n_on_the_port_is_named(self):
        import n8n_client

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                self.send_response(404)
                self.send_header("Content-Length", "5")
                self.end_headers()
                self.wfile.write(b"nope.")
        srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        with mock.patch("builtins.print"):
            with self.assertRaises(n8n_client.N8NError) as cm:
                n8n_client.N8N(f"http://127.0.0.1:{srv.server_port}").wait_ready(0)
        self.assertIn("does not look like n8n", str(cm.exception))

    def test_login_limit_message_is_printed_once(self):
        import n8n_client
        c = scripted([(429, {}), (429, {}), (429, {}), (200, {}), (200, {"data": {"versionCli": "1"}})])
        with mock.patch.object(n8n_client.time, "sleep"), mock.patch("builtins.print") as pr:
            c.login()
        self.assertEqual(pr.call_count, 1)

    def test_run_command_pins_the_image(self):
        import n8n_client
        self.assertIn("n8nio/n8n:2.49.9", n8n_client.RUN_CMD)
        for fn in ("README.md", "CASE.md"):
            self.assertIn("n8nio/n8n:2.49.9", read(fn))


class SlowWebhookTests(unittest.TestCase):
    def test_a_webhook_that_does_not_answer_is_pending_not_a_crash(self):
        import run_case
        import time as _t

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                _t.sleep(1.0)
                try:
                    self.send_response(200)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                except OSError:
                    pass
        srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.assertIsNone(run_case.post_lead(f"http://127.0.0.1:{srv.server_port}", {"name": "x"}, timeout=0.2))

    def test_waiting_for_runs_goes_on_while_n8n_is_slow_and_says_so_once(self):
        import run_case
        polls = []

        class N:
            def executions(self):
                polls.append(1)
                return [{"id": 1, "status": "success"}] if len(polls) < 4 else [{"id": 1, "status": "success"}, {"id": 2, "status": "success"}]
        clock = iter(range(0, 1000, 3))
        with mock.patch.object(run_case.time, "sleep"), mock.patch.object(run_case.time, "time", side_effect=lambda: next(clock)), \
                mock.patch("builtins.print") as pr:
            ex = run_case.finished_executions(N(), set(), 2)
        self.assertEqual(len(ex), 2)
        self.assertEqual(pr.call_count, 1)
        self.assertIn("slow to start a run", pr.call_args[0][0])

    def test_a_run_that_never_finishes_stops_with_a_rerun_hint(self):
        import run_case, n8n_client

        class N:
            def executions(self):
                return []
        with self.assertRaises(n8n_client.N8NError) as cm:
            run_case.finished_executions(N(), set(), 1, timeout=0)
        self.assertIn("run python3 run_case.py again", str(cm.exception))
        self.assertNotIn("\n", str(cm.exception))

    def test_stage_with_a_pending_post_still_counts_every_lead(self):
        import run_case

        class N:
            base = "http://x"
            sent = 0
            def set_credential(self, *a):
                return "c"
            def replace_workflow(self, *a):
                return "w"
            def executions(self):
                return [{"id": i, "status": "success"} for i in range(self.sent)]
        n = N()

        def fake_post(base, lead):
            n.sent += 1
            with mock_services.LOCK:
                mock_services.STATE["notices"].append("Lead without email " + lead["name"])
            return None if lead["name"] == "b" else 200
        with mock.patch.object(run_case, "post_lead", fake_post):
            res, log = run_case.run_stage(n, [{"name": "a"}, {"name": "b"}], "before", "workflow-before.json", run_case.EXPIRED)
        self.assertEqual((res["notified_no_email"], res["exec_success"], res["webhook_codes"]), (2, 2, [200]))
        self.assertTrue(any("run still pending" in line for line in log))

    def test_a_non_n8n_program_on_the_port_fails_in_about_twelve_seconds(self):
        import n8n_client

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                self.send_response(404)
                self.send_header("Content-Length", "5")
                self.end_headers()
                self.wfile.write(b"nope.")
        srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        clock = iter(range(0, 1000, 4))
        with mock.patch.object(n8n_client.time, "sleep"), mock.patch.object(n8n_client.time, "time", side_effect=lambda: next(clock)), \
                mock.patch("builtins.print"):
            with self.assertRaises(n8n_client.N8NError) as cm:
                n8n_client.N8N(f"http://127.0.0.1:{srv.server_port}").wait_ready(120)
        self.assertIn("another program holds that port", str(cm.exception))
        self.assertIn("5679", str(cm.exception))

    def test_other_owner_message_offers_a_second_container(self):
        import n8n_client
        self.assertIn("5679", n8n_client.FRESH_HINT)
        self.assertIn("N8N_URL", n8n_client.FRESH_HINT)
        self.assertIn("n8n-case-demo", n8n_client.ALT_RUN_CMD)

    def test_sample_leads_are_plain_addresses(self):
        leads = load("leads.json")
        self.assertEqual(len(leads), 10)
        self.assertTrue(all("@" in l["email_address"] and "(at)" not in l["email_address"] for l in leads))


class ResultPageTests(unittest.TestCase):
    def summary(self, **over):
        base = {"label": "x", "sent": 7, "stored": 0, "notified_new": 0, "notified_no_email": 7, "enrich_ok": 0, "enrich_401": 0,
                "crm_429": 0, "unknown_company": 0, "exec_success": 7, "exec_error": 0, "webhook_codes": [200]}
        s = {"n8n_version": "9.8.7", "before": dict(base), "step1": dict(base, notified_no_email=0, enrich_401=7, exec_success=0, exec_error=7),
             "after": dict(base, stored=7, notified_new=7, notified_no_email=0, enrich_ok=7, crm_429=2, unknown_company=1)}
        s["after"].update(over)
        return s

    def test_every_number_comes_from_the_summary(self):
        import build_result
        page = build_result.render(self.summary())
        self.assertIn("9.8.7", page)
        self.assertIn(">7</dt>", page)
        self.assertNotIn("of 10", page)          # the case's own 10 never leaks in
        self.assertIn('<i class="on"></i>' * 7, page)

    def test_the_real_summary_page_matches_the_saved_numbers(self):
        import build_result
        s = load("run-summary.json")
        page = build_result.render(s)
        self.assertIn("none of its leads", page)
        self.assertEqual(page.count('<i class="on"></i>'), s["after"]["stored"])
        self.assertEqual(page, read("result.html"))

    def test_text_is_escaped(self):
        import build_result
        s = self.summary()
        s["n8n_version"] = "<script>x</script>"
        self.assertNotIn("<script>x", build_result.render(s))

    def test_page_is_self_contained(self):
        text = read("result.html")
        for bad in ("http://", "https://", "<script", "<link", "@import", "url("):
            self.assertNotIn(bad, text)
        self.assertIn("prefers-color-scheme: dark", text)

    def test_wording_follows_the_numbers_when_not_every_lead_failed(self):
        import build_result
        s = self.summary(stored=5)
        s["before"].update(notified_no_email=3)
        s["step1"].update(enrich_401=4)
        s["after"].update(crm_429=0)
        page = build_result.render(s)
        self.assertNotIn("all 5 arrived", page)
        self.assertIn("5 of 7 arrived", page)
        self.assertIn("3 of the 7 leads", page)
        self.assertIn("4 of 7 were refused", page)
        self.assertNotIn("Each was retried", page)

    def test_table_uses_row_and_cell_roles(self):
        page = read("result.html")
        self.assertIn('role="table"', page)
        self.assertEqual(page.count('role="row"'), page.count('role="cell"') // 3 + 1)

    def test_partial_save_fills_only_that_many_squares(self):
        import build_result
        page = build_result.render(self.summary(stored=3))
        self.assertIn('<i class="on"></i>' * 3 + "<i></i>", page)


if __name__ == "__main__":
    unittest.main()
