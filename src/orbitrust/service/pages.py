"""
Bare fallback pages: the check page a QR code opens, and a batch table.

The front end's own pages replace these; they exist so the demo works
end to end before it is ready.
To send QR codes to the front end instead, set ORBITRUST_VERIFY_URL.
"""

import html

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

router = APIRouter(prefix="/fallback")

STYLE = """
body { font-family: Arial, sans-serif; margin: 16px; color: #222; max-width: 900px; }
.ok { color: #2e7d32; } .bad { color: #c62828; } .none { color: #777; }
.banner { padding: 14px; border-radius: 6px; font-size: 20px; margin: 12px 0; }
.banner.ok { background: #e8f5e9; } .banner.bad { background: #ffebee; }
table { border-collapse: collapse; width: 100%; font-size: 14px; }
td, th { border-bottom: 1px solid #ddd; padding: 4px 6px; text-align: left; }
.supported { border-left: 5px solid #2e7d32; } .date_differs { border-left: 5px solid #f2a541; }
.not_detectable, .inconclusive { border-left: 5px solid #999; }
"""

VERIFY_SCRIPT = """
const record = new URLSearchParams(location.search).get("record");
const out = document.getElementById("out");
fetch("/api/verify", {method: "POST", headers: {"Content-Type": "application/json"},
                      body: JSON.stringify({record_id: record})})
  .then(reply => reply.json())
  .then(report => {
    const head = report.ok ? '<div class="banner ok">Record unchanged</div>'
                           : '<div class="banner bad">Record does not check out</div>';
    const rows = (report.checks || []).map(check => {
      const mark = check.ok === true ? "ok" : (check.ok === false ? "bad" : "none");
      const word = check.ok === true ? "ok" : (check.ok === false ? "failed" : "not run");
      return `<tr><td>${check.name}</td><td class="${mark}">${word}</td>`
        + `<td>${check.detail}</td></tr>`;
    }).join("");
    out.innerHTML = head + `<table>${rows}</table>`;
  })
  .catch(() => { out.textContent = "The check could not run."; });
"""

REGISTER_SCRIPT = """
const out = document.getElementById("out");
fetch("/api/batches").then(reply => reply.json()).then(list => {
  const last = list.batches[list.batches.length - 1];
  if (!last) { out.textContent = "No batch yet."; return; }
  return fetch(`/api/batches/${last.batch_id}`).then(reply => reply.json()).then(batch => {
    const first = (a, b) => (b.priority ?? -1) - (a.priority ?? -1);
    const rows = batch.rows.slice().sort(first).map(row => {
      const bracket = row.bracket_from_utc
        ? `${row.bracket_from_utc.slice(0, 16)} to ${row.bracket_to_utc.slice(0, 16)}` : "";
      return `<tr class="${row.verdict || ""}"><td>${row.label}</td><td>${row.claimed_date}</td>`
        + `<td>${row.verdict || "failed"}</td><td>${bracket}</td><td>${row.group_size}</td>`
        + `<td>${row.priority ?? ""}</td>`
        + `<td><a href="/api/results/${row.claim_id}/certificate">certificate</a></td></tr>`;
    }).join("");
    out.innerHTML = `<p>${batch.label}: ${batch.rows_done} of ${batch.rows_total} claims, `
      + `${JSON.stringify(batch.counts)}</p><table><tr><th>claim</th><th>claimed date</th>`
      + `<th>verdict</th><th>window (UTC)</th><th>claims in building</th>`
      + `<th>review priority</th><th></th></tr>`
      + `${rows}</table>`;
  });
});
"""


def page(title, script):
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport"'
        f' content="width=device-width, initial-scale=1"><title>{html.escape(title)}</title>'
        f"<style>{STYLE}</style></head><body><h1>{html.escape(title)}</h1>"
        f'<div id="out">Checking...</div><script>{script}</script></body></html>'
    )


@router.get("/verify", response_class=HTMLResponse)
def verify_page():
    return page("Check a certificate", VERIFY_SCRIPT)


@router.get("/register", response_class=HTMLResponse)
def register_page():
    return page("Register view (fallback)", REGISTER_SCRIPT)
