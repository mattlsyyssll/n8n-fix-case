# n8n fix case: a lead form workflow that saved 0 of 10 leads

## Problem
A lead form posts to an n8n webhook. The workflow checks for an email, looks up the company, saves the contact in a CRM, and tells the team.

After the form tool renamed its field from `email` to `email_address`, every lead went to the "no email" branch. n8n showed 10 of 10 runs as successful. The CRM received 0 contacts. The team received 10 notices saying "Lead without email".

A second fault sat behind the first. The enrichment service token had expired. It only shows once the first fault is fixed.

## What was fixed
| # | Fault | What it did | Fix |
|---|-------|-------------|-----|
| 1 | The "Has email?" check read `body.email`. The form now sends `body.email_address`. | All leads took the "no email" branch. Runs looked successful. | The check and the enrichment call read `email_address`, and fall back to `email`. |
| 2 | The credential held an expired token. | After fix 1, every enrichment call answered 401 and every run ended in error. | Credential updated with a valid token. The token itself is not in the workflow file. |
| 3 | One failed enrichment call stopped the whole run, so the lead was lost. | A lead was dropped because of an optional lookup. | The enrichment node continues on error. A missing company is saved as "unknown". |
| 4 | The CRM answers 429 (rate limit) on every 4th call. The save node had no retry. | Leads would be lost at random once fixes 1 and 2 were in. | The save node tries up to 3 times in all, 500 ms apart. |

## Numbers (same 10 leads, run in n8n, `run-summary.json`)
| | Before | Fix 1 only | After |
|---|---:|---:|---:|
| Leads sent to the webhook | 10 | 10 | 10 |
| Leads saved in the CRM | 0 | 0 | 10 |
| "New lead" notices | 0 | 0 | 10 |
| "Lead without email" notices | 10 | 0 | 0 |
| Enrichment calls refused (401) | 0 | 10 | 0 |
| CRM calls refused (429) | 0 | 0 | 3 (all retried and saved) |
| n8n runs: success / error | 10 / 0 | 0 / 10 | 10 / 0 |

Files: `result.html`, `result.png`, `output.txt`, `run-before.log`, `run-step1.log`, `run-after.log`, `workflow-before.json`, `workflow-step1-field-only.json`, `workflow-after.json`.

## What was real and what was not
| Part | Status |
|---|---|
| n8n | Real. Version 2.49.9 in Docker (`n8nio/n8n`). The workflows were imported, activated and triggered through its webhook. |
| Enrichment service, CRM, team notifier | Local stand-ins in `mock_services.py`. The faults (401, 429) are scripted and counted by calls, so a run gives the same numbers. |
| The form | Replaced by `run_case.py`, which posts `leads.json`. |
| Counts | Taken from what the stand-in services received, not from n8n's own display. n8n's run counts are listed separately. |

A real client's services, credentials and field names will differ. The method (post real payloads, count what arrives at the end) carries over. The numbers do not.

## What a person still checks
- The real form: send one lead from the live form and confirm the field name in the webhook's "Test" view.
- The real credential: create a fresh token in the enrichment service and paste it into the n8n credential.
- The 429 retry: the retry settings fit this mock. A real CRM may need a longer wait.
- Contacts saved with company "unknown" (no company found, or the lookup failed). These are visible in the CRM, not in n8n's error list.
- Whether the "no email" branch should alert someone by a different route.

## Run it
```
docker run -d --name n8n-case -p 127.0.0.1:5678:5678 --add-host=host.docker.internal:host-gateway n8nio/n8n:2.49.9
python3 run_case.py
```
`run_case.py` creates the local owner login, imports each workflow, sends the leads, and writes the files above. Tests that need no n8n: `python3 -m unittest discover -s tests` (50 tests).
