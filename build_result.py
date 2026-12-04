"""Writes result.html, a before/after result page, from run-summary.json. Standard library only.
Every number on the page is read from run-summary.json; nothing is typed into the page by hand.
Usage:  python3 build_result.py [run-summary.json] [result.html]
"""
import html, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))

CSS = """:root {
  color-scheme: light dark;
  --paper: oklch(94% 0.008 245);
  --paper-2: oklch(90% 0.012 245);
  --ink: oklch(20% 0.020 250);
  --neutral-1: oklch(84% 0.012 245);
  --neutral-2: oklch(60% 0.016 245);
  --neutral-4: oklch(42% 0.018 250);
  --accent: oklch(38% 0.135 250);
  --bad: oklch(46% 0.170 28);
  --good: oklch(42% 0.120 150);
  --band-bg: oklch(22% 0.030 250);
  --band-ink: oklch(94% 0.008 245);
  --band-muted: oklch(78% 0.014 245);
  --band-rule: oklch(40% 0.030 250);
  --font-display: "Iowan Old Style", "Palatino Linotype", Palatino, "Book Antiqua", serif;
  --font-body: "Avenir Next", "Segoe UI Variable Text", "Segoe UI", Seravek, "Gill Sans Nova", Ubuntu, Calibri, sans-serif;
  --text-sm: 0.875rem;
  --text-base: 1.0625rem;
  --text-lg: 1.375rem;
  --text-xl: 2rem;
  --text-2xl: clamp(2.25rem, 3.4vw + 1rem, 3.5rem);
  --text-num: clamp(7rem, 15vw, 11.5rem);
  --sp-1: 0.25rem; --sp-2: 0.5rem; --sp-3: 0.75rem; --sp-4: 1rem; --sp-6: 1.5rem;
  --sp-8: 2rem; --sp-12: 3rem; --sp-16: 4rem; --sp-24: 6rem; --sp-36: 9rem;
  --gutter: clamp(1rem, 4vw, 3rem);
  --radius: 2px;
}
@media (prefers-color-scheme: dark) {
  :root {
    --paper: oklch(15% 0.014 250);
    --paper-2: oklch(19% 0.016 250);
    --ink: oklch(94% 0.008 245);
    --neutral-1: oklch(30% 0.016 250);
    --neutral-2: oklch(52% 0.018 250);
    --neutral-4: oklch(76% 0.014 245);
    --accent: oklch(78% 0.110 245);
    --bad: oklch(72% 0.150 28);
    --good: oklch(76% 0.130 150);
    --band-bg: oklch(21% 0.022 250);
    --band-ink: oklch(94% 0.008 245);
    --band-muted: oklch(76% 0.014 245);
    --band-rule: oklch(34% 0.022 250);
  }
}
* { box-sizing: border-box; }
html, body { overflow-x: clip; }
body {
  margin: 0; background: var(--paper); color: var(--ink);
  font-family: var(--font-body); font-size: var(--text-base); line-height: 1.6;
  font-variant-numeric: tabular-nums lining-nums;
}
@media (prefers-color-scheme: dark) { body { font-weight: 350; } }
h1, h2, h3, p, ol, ul, dl, dd { margin: 0; }
.wrap { max-width: 80rem; margin-inline: auto; padding-inline: var(--gutter); }
.mast { border-bottom: 1px solid var(--neutral-1); }
.mast .wrap { display: flex; flex-wrap: wrap; justify-content: space-between; gap: var(--sp-1) var(--sp-6); padding-block: var(--sp-4); font-size: var(--text-sm); color: var(--neutral-4); }
.mast b { color: var(--ink); font-weight: 600; }
#hero { background: var(--paper); max-width: 56rem; padding-block: var(--sp-16) var(--sp-24); }
.kicker { font-size: var(--text-sm); font-weight: 600; letter-spacing: 0.1em; text-transform: uppercase; color: var(--accent); }
h1 { font-family: var(--font-display); font-weight: 600; font-size: var(--text-2xl); line-height: 1.1; letter-spacing: -0.02em; text-wrap: balance; margin-top: var(--sp-4); max-width: 22ch; }
.lede { margin-top: var(--sp-6); max-width: 60ch; font-size: var(--text-lg); line-height: 1.5; text-wrap: pretty; color: var(--ink); }
.pair { display: flex; flex-wrap: wrap; align-items: flex-end; gap: var(--sp-8) var(--sp-12); margin-top: var(--sp-16); }
.stat { flex: 1 1 18rem; min-width: 0; }
.stat .label { font-size: var(--text-sm); font-weight: 600; letter-spacing: 0.1em; text-transform: uppercase; }
.stat.before .label, .stat.before .big-num { color: var(--bad); }
.stat.after .label, .stat.after .big-num { color: var(--good); }
.big-num { display: flex; align-items: baseline; gap: var(--sp-3); font-family: var(--font-display); font-weight: 700; font-size: var(--text-num); line-height: 0.95; letter-spacing: -0.04em; margin-top: var(--sp-2); }
.stat .what { margin-top: var(--sp-3); font-size: var(--text-lg); color: var(--neutral-4); max-width: 26ch; text-wrap: pretty; }
.squares { display: grid; grid-template-columns: repeat(10, 1.25rem); gap: var(--sp-1); margin-top: var(--sp-4); }
.stat.before { --stat: var(--bad); }
.stat.after { --stat: var(--good); }
.squares i { width: 1.25rem; height: 1.25rem; border-radius: var(--radius); border: 2px solid var(--stat); }
.squares i.on { background: var(--stat); }
.squares-note { font-size: var(--text-sm); color: var(--neutral-4); margin-top: var(--sp-2); }
#ledger { background: var(--paper-2); padding-block: var(--sp-16); }
h2 { font-family: var(--font-display); font-weight: 600; font-size: var(--text-xl); line-height: 1.15; letter-spacing: -0.015em; text-wrap: balance; }
.sec-note { margin-top: var(--sp-2); max-width: 60ch; color: var(--neutral-4); text-wrap: pretty; }
.rows { max-width: 52rem; margin-top: var(--sp-8); border-top: 2px solid var(--ink); }
.row { display: grid; grid-template-columns: minmax(0, 1fr) 6rem 6rem; align-items: baseline; gap: var(--sp-4); padding-block: var(--sp-4); border-bottom: 1px solid var(--neutral-1); }
.row.head { padding-block: var(--sp-2); font-size: var(--text-sm); font-weight: 600; letter-spacing: 0.1em; text-transform: uppercase; color: var(--neutral-4); }
.row.head span:nth-child(n+2), .row .n { text-align: right; }
.row .t { text-wrap: pretty; }
.row .t small { display: block; font-size: var(--text-sm); color: var(--neutral-4); }
.row .n { font-family: var(--font-display); font-weight: 700; font-size: var(--text-xl); line-height: 1; }
.row .n.bad { color: var(--bad); }
.row .n.good { color: var(--good); }
.row .n.flat { color: var(--ink); }
#stages { padding-block: var(--sp-24); }
.stage { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--sp-4); padding-block: var(--sp-8); border-top: 1px solid var(--neutral-1); }
.stage:first-of-type { margin-top: var(--sp-8); border-top: 2px solid var(--ink); }
.stage .tag { margin: 0; font-size: var(--text-sm); font-weight: 600; letter-spacing: 0.1em; text-transform: uppercase; color: var(--accent); }
.stage h3 { font-family: var(--font-display); font-weight: 600; font-size: var(--text-lg); line-height: 1.25; margin-top: var(--sp-1); text-wrap: balance; }
.stage p { color: var(--neutral-4); margin-top: var(--sp-2); max-width: 50ch; text-wrap: pretty; }
.stage dl { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: var(--sp-1) var(--sp-4); align-content: start; }
.stage dt { font-family: var(--font-display); font-weight: 700; font-size: var(--text-xl); line-height: 1.2; text-align: right; min-width: 2.5ch; }
.stage dd { align-self: center; text-wrap: pretty; }
.stage .bad { color: var(--bad); }
.stage .good { color: var(--good); }
.stage .flat { color: var(--ink); }
@media (min-width: 56rem) {
  .stage { grid-template-columns: minmax(0, 5fr) minmax(0, 4fr); gap: var(--sp-12); }
}
#close { background: var(--band-bg); color: var(--band-ink); padding-block: var(--sp-24); }
#close h2 { color: var(--band-ink); }
#close .sec-note { color: var(--band-muted); }
.fixes { list-style: none; padding: 0; margin-top: var(--sp-8); border-top: 1px solid var(--band-rule); counter-reset: fix; }
.fixes li { counter-increment: fix; display: grid; grid-template-columns: 2.5rem minmax(0, 1fr); align-items: baseline; gap: var(--sp-8); padding-block: var(--sp-6); border-bottom: 1px solid var(--band-rule); }
.fixes li::before { content: counter(fix); font-family: var(--font-display); font-weight: 700; font-size: 2.5rem; line-height: 1; color: var(--band-ink); text-align: left; }
.fixes b { display: block; font-family: var(--font-display); font-weight: 600; font-size: var(--text-lg); line-height: 1.25; color: var(--band-ink); }
.fixes span { display: block; margin-top: var(--sp-1); color: var(--band-muted); text-wrap: pretty; }
.real { display: grid; gap: var(--sp-8) var(--sp-12); margin-top: var(--sp-36); max-width: 52rem; }
@media (min-width: 56rem) { .real { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); } }
.fixes { max-width: 52rem; }
.real h3 { font-size: var(--text-sm); font-weight: 600; letter-spacing: 0.1em; text-transform: uppercase; color: var(--band-muted); }
.real p { margin-top: var(--sp-2); max-width: 46ch; text-wrap: pretty; }
.sign { margin-top: var(--sp-16); padding-top: var(--sp-4); border-top: 1px solid var(--band-rule); font-size: var(--text-sm); color: var(--band-muted); }

@media (max-width: 40rem) {
  #hero { padding-block: var(--sp-12) var(--sp-16); }
  .pair { flex-wrap: nowrap; gap: var(--sp-4); margin-top: var(--sp-12); }
  .stat { flex: 1 1 0; }
  .squares { grid-template-columns: repeat(5, 1.25rem); }
  .stat .what { font-size: var(--text-base); }
  .row { grid-template-columns: minmax(0, 1fr) 3.75rem 3.75rem; gap: var(--sp-6); }
  .fixes li { gap: var(--sp-4); }
  #close { --sp-36: 6rem; }
  .row .n { font-size: var(--text-lg); }
  #ledger { padding-block: var(--sp-12); }
  #stages, #close { padding-block: var(--sp-16); }
}
@media print {
  :root { --paper: oklch(98% 0.004 245); --paper-2: oklch(94% 0.008 245); }
  #close { background: var(--paper-2); color: var(--ink); }
  #close h2, .fixes b { color: var(--ink); }
  .fixes li::before, .real h3, #close .sec-note, .fixes span, .sign { color: var(--neutral-4); }
  .fixes, .fixes li, .sign { border-color: var(--neutral-1); }
}
"""


def e(v):
    return html.escape(str(v))


def squares(filled, total, label):
    return (f'<div class="squares" role="img" aria-label="{e(label)}">'
            + "".join('<i class="on"></i>' if k < filled else "<i></i>" for k in range(total)) + "</div>")


def render(summary):
    b, m, a = summary["before"], summary["step1"], summary["after"]
    n = a["sent"]
    ver = summary.get("n8n_version") or "unknown"

    if b["stored"] == 0 and a["stored"] == a["sent"]:
        headline = "A lead form that saved none of its leads, then all of them."
    else:
        headline = f"A lead form that saved {b['stored']} of {n} leads, then {a['stored']} of {n}."

    all_b = "every" if b["notified_no_email"] == b["sent"] else f"{b['notified_no_email']} of the {b['sent']}"
    lead_subject = "Every lead" if all_b == "every" else f"{all_b} leads"
    runs_ok = ("every run" if b["exec_success"] == b["sent"] else f"{b['exec_success']} of {b['sent']} runs") + " as successful"
    arrived = f"all {a['stored']}" if a["stored"] == a["sent"] else f"{a['stored']} of {a['sent']}"
    refused = "each one was refused" if m["enrich_401"] == m["sent"] else f"{m['enrich_401']} of {m['sent']} were refused"
    retried = " Each was retried and went through." if a["crm_429"] and a["stored"] == a["sent"] else ""
    nothing_broken = ", so nothing looked broken" if b["exec_error"] == 0 else ""

    def row(text, note, bv, av, tone_b, tone_a):
        sub = f"<small>{e(note)}</small>" if note else ""
        return (f'<div class="row" role="row"><span class="t" role="cell">{e(text)}{sub}</span>'
                f'<span class="n {tone_b}" role="cell">{e(bv)}</span><span class="n {tone_a}" role="cell">{e(av)}</span></div>')

    rows = "".join([
        row("Leads saved in the CRM", "The customer list the sales team works from", b["stored"], a["stored"], "bad", "good"),
        row("“New lead” notices sent to the team", "What the team sees when a lead arrives", b["notified_new"], a["notified_new"], "bad", "good"),
        row("“Lead without email” notices sent to the team", "", b["notified_no_email"], a["notified_no_email"], "bad", "good"),
        row("Saves refused for going too fast, then retried and saved", "The CRM limits how fast it accepts contacts", b["crm_429"], a["crm_429"], "flat", "flat"),
        row("Contacts saved with company “unknown”", "No company could be found for that address", b["unknown_company"], a["unknown_company"], "flat", "flat"),
    ])

    stage1 = f"""<article class="stage">
      <div><p class="tag">As found</p>
      <h3>The form renamed its email field. The workflow kept looking for the old name.</h3>
      <p>{e(lead_subject)} {"was" if all_b == "every" else "were"} sent down the “no email” path. n8n showed {e(b['exec_success'])} of {e(b['sent'])} runs as successful{nothing_broken}.</p></div>
      <dl>
        <dt class="bad">{e(b['stored'])}</dt><dd>of {e(b['sent'])} leads saved in the CRM</dd>
        <dt class="bad">{e(b['notified_no_email'])}</dt><dd>“Lead without email” notices to the team</dd>
        <dt class="flat">{e(b['exec_success'])}</dt><dd>runs shown as successful by n8n</dd>
      </dl></article>"""
    stage2 = f"""<article class="stage">
      <div><p class="tag">After fix 1 only</p>
      <h3>With the field name fixed, a second fault showed: the company lookup’s access token had expired.</h3>
      <p>Leads now got through, and {e(refused)} at the lookup. {e(m['exec_error'])} of {e(m['sent'])} runs ended in error.</p></div>
      <dl>
        <dt class="bad">{e(m['stored'])}</dt><dd>of {e(m['sent'])} leads saved in the CRM</dd>
        <dt class="bad">{e(m['enrich_401'])}</dt><dd>lookups refused (expired token)</dd>
        <dt class="bad">{e(m['exec_error'])}</dt><dd>runs ended in error</dd>
      </dl></article>"""
    stage3 = f"""<article class="stage">
      <div><p class="tag">After all four fixes</p>
      <h3>A fresh token, a lookup that can fail without losing the lead, and a save that retries.</h3>
      <p>The CRM refused {e(a['crm_429'])} saves for arriving too fast.{retried}</p></div>
      <dl>
        <dt class="good">{e(a['stored'])}</dt><dd>of {e(a['sent'])} leads saved in the CRM</dd>
        <dt class="good">{e(a['notified_new'])}</dt><dd>“New lead” notices to the team</dd>
        <dt class="good">{e(a['exec_success'])}</dt><dd>runs ended successfully</dd>
      </dl></article>"""

    fixes = [
        ("Read the new field name.", "The email check and the company lookup now read the new field and fall back to the old one."),
        ("Replace the expired token.", "The lookup’s credential holds a fresh token. The token is not stored in the workflow file."),
        ("Keep going when the lookup fails.", "A failed lookup no longer stops the run. The lead is saved with company “unknown”."),
        ("Retry a refused save.", "When the CRM says “too fast”, the save waits a moment and tries again."),
    ]
    fixes_html = "".join(f"<li><div><b>{e(t)}</b><span>{e(d)}</span></div></li>" for t, d in fixes)

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Lead form fix result</title>
<meta name="description" content="A lead form workflow in n8n saved {e(b['stored'])} of {e(n)} leads, then {e(a['stored'])} of {e(n)} after fix.">
<style>
{CSS}</style>
</head>
<body>
<header class="mast"><div class="wrap">
  <span><b>Lead form to CRM</b> · result record</span>
  <span>n8n {e(ver)} · same {e(n)} leads before and after</span>
</div></header>
<main>
<div class="wrap">
<section id="hero" aria-labelledby="h1">
  <p class="kicker">Result</p>
  <h1 id="h1">{e(headline)}</h1>
  <p class="lede">{e(lead_subject)} that filled in the form {"was" if all_b == "every" else "were"} treated as having no email address. The sales team got {e(b['notified_no_email'])} warnings, the CRM got {e(b['stored'])} contacts, and n8n showed {e(runs_ok)}. After the fix, {e(arrived)} arrived.</p>
  <div class="pair">
    <div class="stat before" role="group" aria-label="Before">
      <p class="label">Before</p>
      <div class="big-num">{e(b['stored'])}</div>
      <p class="what">of {e(b['sent'])} leads saved in the CRM</p>
      {squares(b['stored'], b['sent'], f"{b['stored']} of {b['sent']} leads saved")}
    </div>
    <div class="stat after" role="group" aria-label="After">
      <p class="label">After</p>
      <div class="big-num">{e(a['stored'])}</div>
      <p class="what">of {e(a['sent'])} leads saved in the CRM</p>
      {squares(a['stored'], a['sent'], f"{a['stored']} of {a['sent']} leads saved")}
    </div>
  </div>
  <p class="squares-note">Each square is one lead. Filled means it reached the CRM.</p>
</section>
</div>

<section id="ledger" aria-labelledby="h-ledger"><div class="wrap">
  <h2 id="h-ledger">What changed, line by line</h2>
  <p class="sec-note">Counts come from what the three connected services received, not from n8n’s own display.</p>
  <div class="rows" role="table" aria-label="Before and after counts">
    <div class="row head" role="row"><span role="columnheader">Measure</span><span role="columnheader">Before</span><span role="columnheader">After</span></div>
    {rows}
  </div>
</div></section>

<section id="stages" aria-labelledby="h-stages"><div class="wrap">
  <h2 id="h-stages">Two faults, found one after the other</h2>
  <p class="sec-note">The second fault was hidden behind the first, so the same {e(n)} leads were sent three times.</p>
  {stage1}
  {stage2}
  {stage3}
</div></section>

<section id="close" aria-labelledby="h-fixes"><div class="wrap">
  <h2 id="h-fixes">The four fixes</h2>
  <ol class="fixes">{fixes_html}</ol>
  <div class="real">
    <div><h3>Real</h3><p>n8n {e(ver)}, the workflow files, the form webhook and every run.</p></div>
    <div><h3>Stand-ins</h3><p>The company lookup, the CRM and the team notice are small local programs with scripted faults, so each run gives the same numbers.</p></div>
  </div>
  <p class="sign">Generated from run-summary.json by build_result.py. Steps and files: README.md and CASE.md.</p>
</div></section>
</main>
</body>
</html>
"""


def main(argv):
    src = argv[1] if len(argv) > 1 else os.path.join(HERE, "run-summary.json")
    dst = argv[2] if len(argv) > 2 else os.path.join(HERE, "result.html")
    with open(src, encoding="utf-8") as f:
        summary = json.load(f)
    page = render(summary)
    with open(dst, "w", encoding="utf-8") as f:
        f.write(page)
    print("wrote", dst)


if __name__ == "__main__":
    main(sys.argv)
