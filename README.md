# n8n fix case: a lead form workflow that saved 0 of 10 leads, then 10 of 10

A lead form workflow built in n8n (webhook, company lookup, CRM-style store, team notice), with two faults and two weak spots, then fixed. n8n itself is real and runs in Docker on your machine. The three services the workflow calls are not real services: they are small local stand-ins (`mock_services.py`) with scripted faults, so every run gives the same numbers.

![Result page: 0 of 10 leads saved before the fix, 10 of 10 after](result.png)

`result.html` is the full page as a single file: download it and open it in a browser (GitHub shows its source; the page works offline, light and dark). `run_case.py` writes it from `run-summary.json`. Screenshots of the whole page: `docs/screenshot-1440.png` and `docs/screenshot-375.png`.

## What broke
1. The form tool renamed its field from `email` to `email_address`. The workflow's "Has email?" check kept reading `email`, so every lead took the "no email" branch. n8n showed 10 of 10 runs as successful. The CRM received 0 contacts.
2. The enrichment credential held an expired token. It showed only after fix 1: 10 of 10 runs ended in error.
3. Two weaker spots: one failed lookup stopped the whole run, and the CRM store had no retry for its rate limit (429).

Details and the four fixes: [`CASE.md`](CASE.md).

## Run it
Needs Docker (running) and Python 3.9 or newer. No packages to install. The first `docker run` downloads the n8n image (about 370 MB).

```
git clone https://github.com/mattlsyyssll/n8n-fix-case.git
cd n8n-fix-case
```

Then start n8n and run the case:

```
docker run -d --name n8n-case -p 127.0.0.1:5678:5678 --add-host=host.docker.internal:host-gateway n8nio/n8n:2.49.9
python3 run_case.py
```
n8n needs about 20 seconds to start; `run_case.py` waits for it. The run itself takes about 10 seconds. It creates a local owner login, imports each workflow, posts the 10 leads in `leads.json`, and writes `output.txt`, `run-*.log`, `run-summary.json` and `result.html`. You can run it again on the same container; a quick re-run can take up to a minute because n8n limits logins.

n8n is published on `127.0.0.1` only, because the demo owner login is public in `n8n_client.py`. The stand-in services listen on `127.0.0.1:8780` while the script runs and stop when it ends. On Linux without Docker Desktop the container cannot reach `127.0.0.1` on the host: run `MOCK_HOST=0.0.0.0 python3 run_case.py` instead (all interfaces while it runs).

When done: `docker rm -f n8n-case`.

If port 5678 already runs your own n8n, leave it alone and start a second one beside it:
```
docker run -d --name n8n-case-demo -p 127.0.0.1:5679:5678 --add-host=host.docker.internal:host-gateway n8nio/n8n:2.49.9
N8N_URL=http://127.0.0.1:5679 python3 run_case.py
```
The script only touches its own three workflows and one credential, but a separate container is the safer choice.

n8n 2.49.9 sometimes holds a webhook run for up to a minute before starting it. The script treats that as pending and waits up to 3 minutes; if a run still has not finished it stops with one line and writes no files, and you run it again.

If something fails the script prints one line saying what to do. The usual causes: Docker is not running, n8n is not started, port 5678 or 8780 is taken, or the container holds an owner account that is not the demo one (start a fresh container).

Tests that need no n8n (run on every push, Python 3.9 and 3.13): `python3 -m unittest discover -s tests` (50 tests).

## Measured results (n8n 2.49.9, same 10 leads)
The image is pinned to 2.49.9 because `n8n_client.py` uses n8n's internal editor endpoints, which can change between versions. The script prints the version it found and `run-summary.json` records it.

| | Before | Fix 1 only | After |
|---|---:|---:|---:|
| Leads saved in the CRM | 0 | 0 | 10 |
| "New lead" notices | 0 | 0 | 10 |
| "Lead without email" notices | 10 | 0 | 0 |
| Enrichment calls refused (401) | 0 | 10 | 0 |
| CRM calls refused (429) | 0 | 0 | 3, all retried and saved |
| n8n runs: success / error | 10 / 0 | 0 / 10 | 10 / 0 |

## What is real and what is not
- Real: n8n, the workflow files, the webhook, the runs.
- Stand-ins: the enrichment service, the CRM and the notifier (`mock_services.py`). The tokens are the placeholder strings `EXPIRED-TOKEN-NOT-REAL` and `VALID-TOKEN-NOT-REAL`, set in `run_case.py` and `mock_services.py`. The workflow files hold no token.

## Files
| Path | What it is |
|---|---|
| `workflow-before.json`, `workflow-step1-field-only.json`, `workflow-after.json` | The workflow at each stage. Import into n8n with "Import from file" |
| `build_workflows.py` | Writes those files; the differences are the lines marked FIX |
| `mock_services.py` | The three stand-in services |
| `run_case.py`, `n8n_client.py` | Runs the stages against a local n8n |
| `leads.json` | The 10 sample leads |
| `run-summary.json`, `output.txt`, `run-before.log`, `run-step1.log`, `run-after.log` | What one run measured |
| `build_result.py`, `result.html`, `result.png` | The result page, built from `run-summary.json`, and a screenshot of its top section |
| `docs/` | Screenshots of the whole page at 1440 px and 375 px wide |
| `CASE.md` | The case in detail: faults, fixes, numbers, what a person still checks |
| `tests/` | Unit tests |

Licence: MIT, see `LICENSE`.
