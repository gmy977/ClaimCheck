"""Self-contained, printable HTML for a ClaimCheck result."""

from html import escape


STYLE = """
*{box-sizing:border-box}
body{margin:0;background:white;color:#16322f;font:16px/1.5 "Segoe UI",system-ui,sans-serif;
     font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
main{max-width:1120px;margin:auto;padding:30px 36px 56px}
header,nav,.title,.legend{display:flex;align-items:center;gap:16px;flex-wrap:wrap}
header,.title{justify-content:space-between}
header{border-bottom:1px solid #c8d9d8;padding-bottom:18px}
header strong{font-size:20px}
header strong:before{content:"\\2713";display:inline-block;color:white;background:#007761;
  text-align:center;border-radius:5px;width:30px;height:30px;margin-right:10px}
small,footer,.meta,header span{font-size:14px;color:#506765}
.title{margin:28px 0 14px}
h1{font:normal 38px/1.15 Georgia,serif;margin:0}
select{font:inherit;font-size:14px;color:inherit;border:1px solid #a4b8b5;
  background:white;padding:7px 12px;border-radius:5px}
.supported{--ink:#006853;--fill:#daf3ea}
.contradicted{--ink:#aa2245;--fill:#ffe3e9}
.pending{--ink:#804e00;--fill:#ffefcb}
.legend{gap:8px 24px;font-size:15px}
.legend span:before{content:"";display:inline-block;background:var(--ink);width:10px;
  height:10px;border-radius:2px;margin-right:7px}
nav{gap:4px;display:grid;grid-template-columns:repeat(auto-fit,minmax(min(65px,100%),1fr));margin:19px 0 32px}
nav a{padding:8px 4px;text-decoration:none;font-size:13px;font-weight:600;text-align:center;
  border-bottom:4px solid var(--ink);background:var(--fill);color:var(--ink)}
nav a:hover{background:var(--ink);color:white}
.grid{display:grid;grid-template-columns:minmax(0,2.25fr) 1fr 1fr minmax(148px,1fr);
  gap:18px;padding:18px 12px;align-items:center}
.head{background:#edf4f3;font-size:13px;font-weight:600;padding-block:10px}
article{border-bottom:1px solid #cfdddb;scroll-margin-top:16px;break-inside:avoid}
article:target{background:#f1f8fa;box-shadow:inset 3px 0 #236791}
.id{color:#506765;font-size:13px;margin-right:9px}
.meta{margin-top:4px}
.tag{font-size:14px;font-weight:600;padding:4px 9px;color:var(--ink);
  background:var(--fill);border-radius:4px;justify-self:start}
.actual{color:var(--ink);font-weight:700}
.num{font-size:17px}
.num small{display:none}
details{margin:-5px 12px 17px;font-size:14px}
summary{cursor:pointer;color:#36595a}
summary:hover{text-decoration:underline}
ul{padding:10px 16px;list-style:none;background:#f2f6f7;border-radius:4px}
li{margin:6px 0}
footer{margin-top:22px}
:focus-visible{outline:3px solid #236791;outline-offset:3px}
@media(max-width:740px){
 main{padding:20px 16px}h1{font-size:30px}.head{display:none}
 header{gap:6px}nav{margin-bottom:18px}
 article .grid{grid-template-columns:1fr 1fr;gap:10px;padding:16px 6px}
 .subject{grid-column:1/-1}.num small{display:block;font-size:12px;font-weight:400}
 .tag{grid-column:1/-1}details{margin:0 6px 16px}
}
@media print{select,nav{display:none}main{padding:0}article[hidden]{display:block}}
"""


def tone(status):
    return status if status in ("supported", "contradicted") else "pending"


def evidence_list(evidence):
    entries = []
    for role, matches in evidence.items():
        if not matches:
            entries.append(f"<li>{role.title()}: no match</li>")
        for match in matches:
            cells = " &middot; ".join(f"{escape(k)}: {escape(v) or '(blank)'}"
                                      for k, v in match["row"].items())
            entries.append(f'<li><b>{role.title()} / CSV {match["line"]}</b> &nbsp; {cells}</li>')
    return "<ul>" + "".join(entries) + "</ul>"


def render_html(report, describe):
    results, counts = report["results"], report["summary"]
    total = len(results)
    passed, failed = counts["supported"], counts["contradicted"]
    unresolved = total - passed - failed
    links, entries = [], []
    for i, result in enumerate(results, 1):
        c = result["claim"]
        status = result["status"]
        verdict = status.replace("_", " ").capitalize()
        color = tone(status)
        identifier = escape(c["id"])
        scope, expected = describe(c)
        actual = result["observed"]
        observed = escape(f"{actual} {c['unit']}") if actual is not None else "N/A"
        links.append(f'<a class="{color}" href="#item-{i}" title="{identifier}: {verdict}">'
                     f'{identifier}</a>')
        entries.append(f"""
<article class="{color}" id="item-{i}">
 <div class="grid">
  <div class="subject"><span class="id">{identifier}</span><b>{escape(c['metric'])}</b>
   &middot; {escape(c['kind'])}<div class="meta">{escape(scope)}</div></div>
  <div class="num"><small>Claimed</small>{escape(expected)}</div>
  <div class="num actual"><small>Observed</small>{observed}</div>
  <div class="tag">{verdict}</div>
 </div>
 <details><summary>{escape(result['reason'])} &middot; Evidence</summary>
 {evidence_list(result['evidence'])}</details>
</article>""")
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ClaimCheck | {escape(report['claims'])}</title><style>{STYLE}</style></head>
<body><main>
<header><strong>ClaimCheck</strong><span>{escape(report['claims'])} &nbsp; / &nbsp; {escape(report['csv'])}</span></header>
<div class="title"><h1>Numerical evidence review</h1>
<select aria-label="Filter by outcome" hidden>
<option value="">All claims ({total})</option>
<option value="review">Needs review ({total - passed})</option>
<option value="contradicted">Contradicted ({failed})</option>
<option value="pending">Unresolved ({unresolved})</option>
<option value="supported">Supported ({passed})</option></select></div>
<div class="legend"><span class="supported">{passed} supported</span>
<span class="contradicted">{failed} contradicted</span>
<span class="pending">{unresolved} unresolved</span></div>
<nav aria-label="Claim index">{''.join(links)}</nav>
<div class="grid head"><span>Claim &amp; scope</span><span>Claimed</span><span>Observed</span><span>Outcome</span></div>
{''.join(entries)}
<footer>pp = percentage points. A leading ~ indicates a rounded display value.
Results describe numerical agreement with the supplied rows only.</footer>
</main>
<script>
const filter = document.querySelector('select');
filter.hidden = false;
function applyFilter() {{
  const mode = filter.value;
  document.querySelectorAll('article,nav a').forEach(el => {{
    el.hidden = mode === 'review' ? el.classList.contains('supported') :
                mode !== '' && !el.classList.contains(mode);
  }});
}}
filter.addEventListener('change', applyFilter);
applyFilter();
</script></body></html>"""
