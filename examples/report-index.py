#!/usr/bin/env python3
"""Write BUILD/reports/index.html: one row per check of tests.tsv with its
status, the lynkeus verdict, and a link to its report.

usage: report-index.py TESTS.TSV BUILD_DIR
Reads BUILD/tests/NAME.status (pass/fail), NAME.log (check.sh's message) and
NAME.out (lynkeus's output), all written by `make test`.
"""

import html
import re
import sys
from pathlib import Path


def verdict(out: Path) -> str:
    """The summary line of a lynkeus run, or its stage-1 verdict."""
    if not out.exists():
        return ""
    lines = [l for l in out.read_text(errors="replace").splitlines() if l.strip()]
    if "== summary" in lines:
        rest = lines[lines.index("== summary") + 1:]
        return " — ".join(l for l in rest if not l.startswith("report:"))
    for l in reversed(lines):
        if l.startswith(("identical bytes", "normalized hash")):
            return l
    return lines[-1] if lines else ""


NAV_RE = re.compile(r"<!--suite-nav-->.*?<!--/suite-nav-->", re.S)


def add_nav(report: Path, name: str, status: str, prev: str | None, nxt: str | None) -> None:
    """Put a bar at the top of a report's sticky header linking back to the
    index and to the previous / next check. Safe to run again."""
    def link(n, text):
        return (f"<a href='../{html.escape(n)}/report.html'>{text}</a>" if n
                else f"<span class=off>{text}</span>")
    nav = ("<!--suite-nav--><nav class=suite style='display:flex;gap:14px;align-items:center;"
           "font-size:13px;margin-bottom:6px'>"
           "<a href='../index.html'>↑ all checks</a>"
           f"{link(prev, '‹ ' + html.escape(prev or 'previous'))}"
           f"<b>{html.escape(name)}</b>"
           f"<span style='font-size:11px;font-weight:600;text-transform:uppercase;"
           f"color:{'#1e7b34' if status == 'pass' else '#b3261e'}'>{status}</span>"
           f"{link(nxt, html.escape(nxt or 'next') + ' ›')}"
           "<style>nav.suite a{color:#2457a6;text-decoration:none} nav.suite a:hover{text-decoration:underline}"
           " nav.suite .off{color:#bbb}</style></nav><!--/suite-nav-->")
    doc = NAV_RE.sub("", report.read_text(encoding="utf-8"))
    doc = doc.replace("<header id=top>", "<header id=top>" + nav, 1)
    report.write_text(doc, encoding="utf-8")


def main(tsv: str, build: str) -> None:
    b = Path(build)
    rows, n_pass, n_fail = [], 0, 0
    reports = []   # (name, status) of the checks that have a report, in order
    for line in Path(tsv).read_text().splitlines():
        if line.startswith("#"):
            continue
        if not line.strip():
            rows.append(None)          # blank line in tests.tsv: new group
            continue
        name, a, bb = line.split("\t")[:3]
        status_f = b / "tests" / f"{name}.status"
        status = status_f.read_text().strip() if status_f.exists() else "not run"
        n_pass += status == "pass"
        n_fail += status == "fail"
        log = b / "tests" / f"{name}.log"
        detail = ""
        if status == "fail" and log.exists():
            detail = f"<pre class=log>{html.escape(log.read_text())}</pre>"
        report = b / "reports" / name / "report.html"
        if report.exists():
            reports.append((name, status))
        link = (f"<a href='{html.escape(name)}/report.html'>report</a>"
                if report.exists() else "")
        rows.append(
            f"<tr class='{status.replace(' ', '-')}'><td class=st>{status}</td>"
            f"<td><b>{html.escape(name)}</b></td>"
            f"<td class=files>{html.escape(a)}<br>→ {html.escape(bb)}</td>"
            f"<td>{html.escape(verdict(b / 'tests' / f'{name}.out'))}{detail}</td>"
            f"<td>{link}</td></tr>")

    body = ""
    for r in rows:
        body += "<tr class=sep><td colspan=5></td></tr>" if r is None else r
    total = n_pass + n_fail
    head = (f"{n_pass} / {total} checks passed" if total else "no checks run")
    doc = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>lynkeus examples: {head}</title>
<style>
body{{font:14px/1.45 system-ui,sans-serif;max-width:1200px;margin:2em auto;padding:0 1em;color:#222}}
h1{{font-size:20px}} .head{{font-size:16px;font-weight:600}}
.head.bad{{color:#b3261e}} .head.good{{color:#1e7b34}}
table{{border-collapse:collapse;width:100%}}
td,th{{padding:4px 8px;vertical-align:top;text-align:left;border-bottom:1px solid #eee}}
th{{background:#f6f6f6;font-size:12px;color:#555}}
td.st{{font-weight:600;font-size:12px;text-transform:uppercase;white-space:nowrap}}
tr.pass td.st{{color:#1e7b34}} tr.fail td.st{{color:#b3261e}} tr.fail{{background:#fdf0ef}}
tr.not-run td.st{{color:#999}}
td.files{{font-family:ui-monospace,monospace;font-size:12px;color:#555;white-space:nowrap}}
tr.sep td{{border:0;height:10px}}
pre.log{{background:#fff;border:1px solid #f0c8c4;padding:6px;font-size:12px;white-space:pre-wrap}}
</style></head><body>
<h1>lynkeus example checks</h1>
<p class="head {'bad' if n_fail else 'good'}">{head}{f', {n_fail} failed' if n_fail else ''}</p>
<p>Each row compares two example PDFs; the verdict is lynkeus's summary.
Expected results are in <code>examples/tests.tsv</code>.</p>
<table><tr><th>status</th><th>check</th><th>files (in build/)</th><th>lynkeus verdict</th><th></th></tr>
{body}</table>
</body></html>"""
    for i, (name, status) in enumerate(reports):
        add_nav(b / "reports" / name / "report.html", name, status,
                reports[i - 1][0] if i else None,
                reports[i + 1][0] if i + 1 < len(reports) else None)

    out = b / "reports" / "index.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(doc, encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:3])
