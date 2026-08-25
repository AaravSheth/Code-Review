"""The dashboard pages.

Inlined as strings so the wheel stays a pure-Python package with no data files and
no template engine.

Three constraints that shape everything here:

  * **No CDN, no external scripts or fonts.** A security tool that fetches
    JavaScript from a third party at runtime has outsourced its own integrity, and
    it would leak which repositories you scan to whoever hosts the script. That is
    also why Google sign-in is a plain redirect to Supabase rather than the
    `@supabase/supabase-js` bundle, and why the charts are hand-rolled SVG instead
    of a charting library.
  * **Script and style live at their own routes, never inline.** That is what lets
    the CSP be `script-src 'self'` with no `unsafe-inline`. Findings contain
    attacker-controlled strings -- file paths and code excerpts from a stranger's
    repository -- so `innerHTML` and inline handlers are avoided throughout and
    all text goes in via `textContent`.
  * **Every finding carries a copyable agent prompt.** A report you have to
    manually translate into an edit is a report that does not get acted on. The
    prompt names the file, line, rule and required change, and tells the agent to
    push back rather than invent a fix if the finding looks wrong.
"""

from __future__ import annotations

from html import escape

APP_CSS = """
/* ============================================================
   Design tokens
   ============================================================ */
:root{
  --bg:#0a0d13; --surface:#111621; --surface-2:#161c29; --surface-3:#1c2333;
  --border:#232b3d; --border-soft:#1a2130;
  --text:#e8edf7; --text-2:#9aa6bd; --text-3:#6b7689;
  --accent:#5b8cff; --accent-soft:rgba(91,140,255,.12);
  --ok:#3ddc84; --warn:#f5c451;
  --critical:#ff5d5d; --high:#ff8a5b; --medium:#f5c451; --low:#5b8cff; --info:#6b7689;
  --radius:12px; --radius-sm:8px;
  --shadow:0 1px 2px rgba(0,0,0,.4), 0 8px 24px rgba(0,0,0,.25);
  --sidebar:236px;
  --mono:ui-monospace,SFMono-Regular,"SF Mono",Menlo,Consolas,monospace;
}
*{box-sizing:border-box}
html,body{height:100%}
body{
  margin:0;background:var(--bg);color:var(--text);
  font:15px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI",Inter,Roboto,
       "Helvetica Neue",Arial,sans-serif;
  -webkit-font-smoothing:antialiased;
}
a{color:var(--accent);text-decoration:none}
a:hover{text-decoration:underline}
h1,h2,h3,h4{margin:0;font-weight:600;letter-spacing:-.01em}
::selection{background:var(--accent-soft)}

/* ============================================================
   App shell: fixed sidebar + scrolling content
   ============================================================ */
.shell{display:grid;grid-template-columns:var(--sidebar) 1fr;min-height:100vh}
.sidebar{
  border-right:1px solid var(--border);background:var(--surface);
  padding:20px 14px;display:flex;flex-direction:column;gap:22px;
  position:sticky;top:0;height:100vh;overflow-y:auto;
}
.brand{display:flex;align-items:center;gap:10px;padding:0 8px}
.brand .mark{
  width:30px;height:30px;border-radius:8px;flex-shrink:0;
  background:linear-gradient(140deg,var(--accent),#8b5bff);
  display:grid;place-items:center;font-weight:700;font-size:15px;color:#fff;
}
.brand b{font-size:15.5px;letter-spacing:-.02em}
.brand span{display:block;font-size:11px;color:var(--text-3);font-weight:400;
  letter-spacing:.02em;margin-top:-2px}
.nav{display:flex;flex-direction:column;gap:2px}
.nav-label{font-size:10.5px;text-transform:uppercase;letter-spacing:.09em;
  color:var(--text-3);padding:0 8px;margin-bottom:6px;font-weight:600}
.nav button,.nav a{
  display:flex;align-items:center;gap:10px;width:100%;text-align:left;
  padding:8px 10px;border:0;border-radius:var(--radius-sm);background:none;
  color:var(--text-2);font:inherit;font-size:14px;cursor:pointer;
}
.nav button:hover,.nav a:hover{background:var(--surface-2);color:var(--text);
  text-decoration:none}
.nav button[aria-current=true]{background:var(--accent-soft);color:var(--text);
  font-weight:500}
.nav .ico{width:16px;flex-shrink:0;opacity:.85;text-align:center;font-size:13px}
.nav .tally{margin-left:auto;font-size:11px;color:var(--text-3);
  background:var(--surface-3);padding:1px 7px;border-radius:999px}
.side-foot{margin-top:auto;padding:0 8px;font-size:11.5px;color:var(--text-3);
  display:flex;flex-direction:column;gap:7px}
.side-foot .who{color:var(--text-2);word-break:break-all}

.content{min-width:0;display:flex;flex-direction:column}
.topbar{
  border-bottom:1px solid var(--border);padding:14px 26px;
  display:flex;align-items:center;gap:16px;flex-wrap:wrap;
  background:rgba(10,13,19,.85);backdrop-filter:blur(10px);
  position:sticky;top:0;z-index:20;
}
.topbar h2{font-size:16px;flex-shrink:0}
.topbar .sub{color:var(--text-3);font-size:13px}
.topbar .spacer{flex:1}
.page{padding:24px 26px 80px;max-width:1180px;width:100%}

/* ============================================================
   Controls
   ============================================================ */
.field{display:flex;gap:9px;flex-wrap:wrap;width:100%}
input[type=text],input[type=search]{
  flex:1 1 300px;min-width:0;padding:11px 14px;border-radius:var(--radius-sm);
  border:1px solid var(--border);background:var(--surface-2);color:var(--text);
  font:inherit;font-size:14.5px;
}
input::placeholder{color:var(--text-3)}
input[type=text]:focus,input[type=search]:focus{
  outline:none;border-color:var(--accent);box-shadow:0 0 0 3px var(--accent-soft)}
input[type=number]{width:78px;padding:6px 9px;border-radius:6px;
  border:1px solid var(--border);background:var(--surface-2);color:var(--text);font:inherit}
button{
  padding:10px 17px;border-radius:var(--radius-sm);border:1px solid var(--border);
  background:var(--surface-3);color:var(--text);font:inherit;font-size:14px;
  font-weight:500;cursor:pointer;transition:background .12s,border-color .12s;
}
button:hover:not(:disabled){background:#232c40}
button.primary{background:var(--accent);border-color:var(--accent);color:#fff}
button.primary:hover:not(:disabled){background:#4a7cf0}
button.ghost{background:transparent}
button.danger{background:#8d2b2b;border-color:#a83535;color:#fff}
button.danger:hover:not(:disabled){background:#a13232}
button.sm{padding:5px 11px;font-size:12.5px;font-weight:500}
button:disabled{opacity:.5;cursor:not-allowed}
button:focus-visible,a:focus-visible,input:focus-visible,[tabindex]:focus-visible{
  outline:2px solid var(--accent);outline-offset:2px}
.chips{display:flex;gap:7px;flex-wrap:wrap;align-items:center;margin-top:11px}
.chips button{padding:4px 11px;font-size:12.5px;border-radius:999px;
  background:transparent;color:var(--text-2);font-weight:400}
.chips button:hover{color:var(--text);border-color:var(--accent)}
details.adv{margin-top:13px}
details.adv summary{cursor:pointer;color:var(--text-3);font-size:13.5px;
  list-style:none;user-select:none;display:inline-flex;gap:6px;align-items:center}
details.adv summary::-webkit-details-marker{display:none}
details.adv summary::before{content:"\\203A";transition:transform .15s;display:inline-block}
details.adv[open] summary::before{transform:rotate(90deg)}
details.adv summary:hover{color:var(--text-2)}
.toggles{display:flex;gap:20px;flex-wrap:wrap;margin-top:12px;
  color:var(--text-2);font-size:13.5px}
.toggles label{display:flex;align-items:center;gap:7px;cursor:pointer}
.toggles em{color:var(--text-3);font-style:normal;font-size:12.5px}

/* ============================================================
   Cards, stats, charts
   ============================================================ */
.card{border:1px solid var(--border);border-radius:var(--radius);
  background:var(--surface);padding:20px;box-shadow:var(--shadow)}
.card+.card{margin-top:16px}
.card-head{display:flex;align-items:baseline;gap:12px;margin-bottom:14px;flex-wrap:wrap}
.card-head h3{font-size:14px}
.card-head .sub{color:var(--text-3);font-size:12.5px}

.grid{display:grid;gap:14px}
.grid.stats{grid-template-columns:repeat(auto-fit,minmax(158px,1fr))}
.grid.two{grid-template-columns:1.1fr .9fr}
@media(max-width:900px){
  .grid.two{grid-template-columns:1fr}
  .shell{grid-template-columns:1fr}
  .sidebar{position:static;height:auto;flex-direction:row;align-items:center;
    overflow-x:auto;border-right:0;border-bottom:1px solid var(--border)}
  .nav{flex-direction:row}.nav-label,.side-foot{display:none}
}
.stat{border:1px solid var(--border);border-radius:var(--radius);
  background:var(--surface);padding:15px 17px}
.stat .k{font-size:11px;text-transform:uppercase;letter-spacing:.07em;
  color:var(--text-3);font-weight:600}
.stat .v{font-size:27px;font-weight:700;margin-top:5px;letter-spacing:-.02em;
  line-height:1.15}
.stat .d{font-size:12px;color:var(--text-3);margin-top:2px}

.scoreboard{display:flex;gap:22px;align-items:center;flex-wrap:wrap}
.donut{flex-shrink:0}
.donut text.g{font-size:26px;font-weight:700;letter-spacing:-.02em}
.donut text.s{font-size:9px;fill:var(--text-3);letter-spacing:.08em}
.legend{display:flex;flex-direction:column;gap:7px;font-size:13px;min-width:150px}
.legend div{display:flex;align-items:center;gap:9px}
.legend i{width:9px;height:9px;border-radius:3px;flex-shrink:0}
.legend .n{margin-left:auto;font-variant-numeric:tabular-nums;color:var(--text-2)}
.bars{display:flex;flex-direction:column;gap:9px}
.barrow{display:grid;grid-template-columns:96px 1fr 40px;align-items:center;
  gap:11px;font-size:12.5px}
.barrow .lbl{color:var(--text-2);text-transform:capitalize}
.barrow .track{height:7px;border-radius:4px;background:var(--surface-3);overflow:hidden}
.barrow .fill{height:100%;border-radius:4px;transition:width .35s ease}
.barrow .num{text-align:right;font-variant-numeric:tabular-nums;color:var(--text-2)}

/* ============================================================
   Findings
   ============================================================ */
.filters{display:flex;gap:7px;flex-wrap:wrap;align-items:center;
  padding:13px 0;border-top:1px solid var(--border-soft);margin-top:16px}
.filters button{padding:4px 12px;font-size:11.5px;font-weight:600;border-radius:999px;
  background:transparent;text-transform:uppercase;letter-spacing:.05em}
.filters button[aria-pressed=false]{opacity:.35}
.filters .spacer{flex:1}
.group{margin-top:18px}
.group>h4{font-size:11px;text-transform:uppercase;letter-spacing:.08em;
  color:var(--text-3);margin-bottom:8px}
.finding{border:1px solid var(--border);border-left-width:3px;
  border-radius:var(--radius-sm);padding:14px 16px;margin-bottom:9px;
  background:var(--surface-2)}
.finding .t{display:flex;align-items:center;gap:9px;flex-wrap:wrap}
.finding .t h5{font-size:14.5px;font-weight:600;margin:0}
.rule{font-family:var(--mono);font-size:11px;color:var(--text-3);
  background:var(--bg);padding:2px 7px;border-radius:5px;border:1px solid var(--border)}
.loc{font-family:var(--mono);font-size:12px;color:var(--text-3);margin-top:7px;
  word-break:break-all}
pre{margin:10px 0 0;padding:11px 13px;background:var(--bg);
  border:1px solid var(--border);border-radius:6px;overflow-x:auto;
  font-family:var(--mono);font-size:12px;line-height:1.55}
.msg{color:var(--text-2);font-size:13.5px;margin:9px 0 0;white-space:pre-wrap}
.fix{font-size:13.5px;margin:9px 0 0;padding:9px 12px;border-radius:6px;
  background:rgba(61,220,132,.07);border-left:2px solid var(--ok)}
.fix b{color:var(--ok);font-weight:600}
.acts{display:flex;gap:7px;flex-wrap:wrap;margin-top:11px}
.pill{display:inline-flex;align-items:center;padding:2px 9px;border-radius:999px;
  font-size:10.5px;font-weight:700;text-transform:uppercase;letter-spacing:.06em}

/* ============================================================
   Tables
   ============================================================ */
.tablewrap{overflow-x:auto;margin:0 -4px}
table{width:100%;border-collapse:collapse;font-size:13.5px}
th,td{text-align:left;padding:10px 11px;border-bottom:1px solid var(--border-soft)}
th{color:var(--text-3);font-weight:600;font-size:10.5px;text-transform:uppercase;
  letter-spacing:.07em;white-space:nowrap}
td{color:var(--text-2)}
td.strong{color:var(--text)}
tbody tr:last-child td{border-bottom:0}
tbody tr.clickable{cursor:pointer}
tbody tr.clickable:hover{background:var(--surface-2)}
.avatar{width:24px;height:24px;border-radius:50%;vertical-align:middle;
  margin-right:8px;background:var(--surface-3)}
.mono{font-family:var(--mono);font-size:12px}
.num{font-variant-numeric:tabular-nums}

/* ============================================================
   States
   ============================================================ */
.empty{text-align:center;padding:44px 20px;color:var(--text-3)}
.empty .big{font-size:32px;margin-bottom:10px;opacity:.5}
.empty b{display:block;font-size:16px;color:var(--text);margin-bottom:5px;
  font-weight:600}
.err{color:var(--critical)}
.ok{color:var(--ok)}
.muted{color:var(--text-3);font-size:12.5px}
.hint{color:var(--text-3);font-size:12.5px;margin-top:11px;line-height:1.55}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}
.spinner{display:inline-block;width:13px;height:13px;margin-right:9px;
  border:2px solid var(--border);border-top-color:var(--accent);border-radius:50%;
  animation:spin .75s linear infinite;vertical-align:-2px}
@keyframes spin{to{transform:rotate(360deg)}}
.stages{margin-top:13px;display:flex;flex-direction:column;gap:5px;
  font-size:12.5px;color:var(--text-3)}
.stages .on{color:var(--text)}
.plan{background:var(--surface-2);border-left:2px solid var(--accent);
  padding:10px 13px;margin-top:12px;font-size:13.5px;white-space:pre-wrap;
  border-radius:0 6px 6px 0;color:var(--text-2)}
.toast{position:fixed;bottom:22px;left:50%;transform:translateX(-50%);
  background:var(--surface-3);border:1px solid var(--border);color:var(--text);
  padding:10px 18px;border-radius:999px;font-size:13.5px;z-index:100;
  box-shadow:var(--shadow);animation:rise .2s ease}
@keyframes rise{from{opacity:0;transform:translate(-50%,8px)}}
.center{max-width:400px;margin:14vh auto;text-align:center}
.gbtn{display:inline-flex;align-items:center;justify-content:center;gap:11px;
  width:100%;padding:12px 18px;border-radius:var(--radius-sm);background:#fff;
  color:#1f1f1f;font-weight:600;font-size:14.5px;border:1px solid #dadce0}
.gbtn:hover{background:#f5f6f7;text-decoration:none}
.tabs{display:flex;gap:4px;border-bottom:1px solid var(--border);margin-bottom:18px}
.tab{padding:9px 15px;border:0;background:none;color:var(--text-3);cursor:pointer;
  border-bottom:2px solid transparent;font-size:13.5px;font-weight:500}
.tab[aria-selected=true]{color:var(--text);border-bottom-color:var(--accent)}
.banner{border:1px solid var(--border);border-left:3px solid var(--warn);
  background:rgba(245,196,81,.06);border-radius:var(--radius-sm);
  padding:12px 15px;margin-bottom:16px;font-size:13.5px;color:var(--text-2)}
"""


def asset_version() -> str:
    """Content hash of the front-end bundle, used to bust the browser cache.

    Without this, the browser keeps a cached app.js for the life of its
    `max-age` and a fixed bug appears not to be fixed. Hashing the actual content
    means the URL changes exactly when the code changes -- no manual version bump
    to forget.
    """
    import hashlib

    digest = hashlib.sha256()
    for blob in (APP_CSS, _SHARED_JS, APP_JS, ADMIN_JS, LOGIN_JS, CALLBACK_JS):
        digest.update(blob.encode("utf-8"))
    return digest.hexdigest()[:12]


def _shell(title: str, body: str, *, script: str = "app.js") -> str:
    version = asset_version()
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="theme-color" content="#0a0d13">
<meta name="description" content="CodeSentry - security-first AI code review">
<title>{escape(title)}</title>
<link rel="manifest" href="/manifest.webmanifest">
<link rel="icon" type="image/svg+xml" href="/static/icon.svg">
<link rel="apple-touch-icon" href="/static/icon-192.png">
<link rel="stylesheet" href="/static/app.css?v={version}">
</head>
<body>
{body}
<script src="/static/{escape(script)}?v={version}" defer></script>
</body>
</html>
"""


def _sidebar(*, auth_enabled: bool, admin: bool = False) -> str:
    account = (
        """
    <div class="side-foot">
      <span class="who" id="who"></span>
      <a href="/admin" id="adminlink" hidden>Admin console</a>
      <button class="sm ghost" id="signout" type="button">Sign out</button>
    </div>"""
        if auth_enabled
        else """
    <div class="side-foot">
      <span>Local mode &middot; no sign-in</span>
      <span id="llmstate"></span>
    </div>"""
    )
    return f"""
  <aside class="sidebar">
    <div class="brand">
      <div class="mark">CS</div>
      <div><b>CodeSentry</b><span>code review agent</span></div>
    </div>
    <nav class="nav">
      <div class="nav-label">Review</div>
      <button type="button" data-view="scan" aria-current="true">
        <span class="ico">&#9655;</span> New review</button>
      <button type="button" data-view="result">
        <span class="ico">&#9635;</span> Findings <span class="tally" id="t-find"></span></button>
      <div class="nav-label" style="margin-top:14px">Insight</div>
      <button type="button" data-view="analytics">
        <span class="ico">&#9650;</span> Analytics</button>
      <button type="button" data-view="history">
        <span class="ico">&#8635;</span> History <span class="tally" id="t-hist"></span></button>
      <button type="button" data-view="rules">
        <span class="ico">&#9678;</span> Rules <span class="tally" id="t-rules"></span></button>
    </nav>{account}
  </aside>"""


def page_dashboard(*, auth_enabled: bool) -> str:
    return _shell(
        "CodeSentry",
        f"""
<div class="shell" id="main" data-auth="{str(auth_enabled).lower()}">
{_sidebar(auth_enabled=auth_enabled)}
  <div class="content">
    <div class="topbar">
      <h2 id="pagetitle">New review</h2>
      <span class="sub" id="pagesub"></span>
      <span class="spacer"></span>
      <button class="sm ghost" id="install" type="button" hidden>Install app</button>
    </div>
    <div class="page">
      <div id="gate" hidden></div>
      <div id="views" hidden>
        <section data-panel="scan"></section>
        <section data-panel="result" hidden></section>
        <section data-panel="analytics" hidden></section>
        <section data-panel="history" hidden></section>
        <section data-panel="rules" hidden></section>
      </div>
    </div>
  </div>
</div>
""",
    )


def page_login(*, supabase_url: str, supabase_anon_key: str) -> str:
    """Sign-in page.

    The Google handshake is a plain redirect to Supabase's `authorize` endpoint,
    so no third-party JavaScript is loaded and no Google credential ever reaches
    this server. The anon key is public by design.
    """
    return _shell(
        "Sign in - CodeSentry",
        f"""
<div class="page">
  <div class="center"
       data-supabase-url="{escape(supabase_url)}"
       data-anon-key="{escape(supabase_anon_key)}"
       id="loginbox">
    <div class="brand" style="justify-content:center;margin-bottom:26px">
      <div class="mark">CS</div>
      <div style="text-align:left"><b>CodeSentry</b><span>code review agent</span></div>
    </div>
    <div class="card">
      <h3 style="margin-bottom:8px">Sign in</h3>
      <p class="muted" style="margin:0 0 22px">
        New accounts need administrator approval before the scanner can be used.
      </p>
      <a class="gbtn" id="google" href="#" rel="noopener">Continue with Google</a>
      <p class="hint">
        Authentication is handled by Supabase. This server never sees your password.
      </p>
    </div>
  </div>
</div>
""",
        script="login.js",
    )


def page_callback() -> str:
    return _shell(
        "Signing in - CodeSentry",
        """
<div class="page">
  <div class="center">
    <p class="muted" id="cbmsg"><span class="spinner"></span>Completing sign-in&hellip;</p>
  </div>
</div>
""",
        script="callback.js",
    )


def page_admin() -> str:
    return _shell(
        "Admin - CodeSentry",
        """
<div class="shell">
  <aside class="sidebar">
    <div class="brand">
      <div class="mark">CS</div>
      <div><b>CodeSentry</b><span>admin console</span></div>
    </div>
    <nav class="nav">
      <div class="nav-label">Manage</div>
      <button type="button" data-tab="pending" aria-current="true">
        <span class="ico">&#9744;</span> Approvals <span class="tally" id="t-pending"></span></button>
      <button type="button" data-tab="users">
        <span class="ico">&#9679;</span> Users</button>
      <button type="button" data-tab="scans">
        <span class="ico">&#9635;</span> Scans</button>
      <button type="button" data-tab="audit">
        <span class="ico">&#9776;</span> Audit log</button>
    </nav>
    <div class="side-foot">
      <span class="who" id="who"></span>
      <a href="/">Back to dashboard</a>
      <button class="sm ghost" id="signout" type="button">Sign out</button>
    </div>
  </aside>
  <div class="content">
    <div class="topbar">
      <h2 id="pagetitle">Approvals</h2>
      <span class="spacer"></span>
    </div>
    <div class="page">
      <div id="gate" hidden></div>
      <div id="adminview" hidden>
        <div class="grid stats" id="stats"></div>
        <div id="panel" style="margin-top:18px"></div>
      </div>
    </div>
  </div>
</div>
""",
        script="admin.js",
    )


def manifest() -> str:
    """PWA manifest, so the dashboard installs as a standalone app."""
    import json

    return json.dumps(
        {
            "name": "CodeSentry - Code Review Agent",
            "short_name": "CodeSentry",
            "description": "Security-first AI code review. Scans whole repositories "
            "including git history, not just the current diff.",
            "start_url": "/",
            "scope": "/",
            "display": "standalone",
            "background_color": "#0a0d13",
            "theme_color": "#0a0d13",
            "orientation": "any",
            "categories": ["developer", "productivity", "security", "utilities"],
            "icons": [
                {
                    "src": "/static/icon.svg",
                    "sizes": "any",
                    "type": "image/svg+xml",
                    "purpose": "any maskable",
                },
                {"src": "/static/icon-192.png", "sizes": "192x192", "type": "image/png"},
                {"src": "/static/icon-512.png", "sizes": "512x512", "type": "image/png"},
            ],
            "shortcuts": [
                {"name": "New review", "url": "/?view=scan"},
                {"name": "History", "url": "/?view=history"},
            ],
        },
        indent=2,
    )


ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">
  <defs>
    <linearGradient id="g" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#5b8cff"/><stop offset="1" stop-color="#8b5bff"/>
    </linearGradient>
  </defs>
  <rect width="512" height="512" rx="112" fill="#0a0d13"/>
  <path d="M256 96l112 44v112c0 74-46 132-112 164-66-32-112-90-112-164V140z"
        fill="none" stroke="url(#g)" stroke-width="26" stroke-linejoin="round"/>
  <path d="M212 252l30 30 62-62" fill="none" stroke="url(#g)" stroke-width="26"
        stroke-linecap="round" stroke-linejoin="round"/>
</svg>
"""

#: Cache-first for the shell, network-only for the API.
#:
#: Scan results are sensitive and must never be written to the Cache Storage API,
#: where they would survive sign-out and be readable by any later script on the
#: origin. So only static assets are cached, and /api/ is explicitly excluded.
SERVICE_WORKER = """
"use strict";
const CACHE = "codesentry-shell-v__VERSION__";
const SHELL = ["/", "/static/app.css", "/static/app.js", "/static/icon.svg",
               "/manifest.webmanifest"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin) return;

  // Never cache API traffic: findings are sensitive and auth-dependent.
  if (url.pathname.startsWith("/api/") || url.pathname.startsWith("/auth/")) return;

  e.respondWith(
    caches.match(e.request).then((hit) =>
      hit || fetch(e.request).then((res) => {
        if (res.ok && res.type === "basic") {
          const copy = res.clone();
          caches.open(CACHE).then((c) => c.put(e.request, copy));
        }
        return res;
      }).catch(() => caches.match("/"))
    )
  );
});
"""


# --------------------------------------------------------------------------- JS

_SHARED_JS = r"""
"use strict";
// Token lives in sessionStorage: cleared when the tab closes, and not shared with
// other tabs the way localStorage is. The strict CSP (script-src 'self', no
// unsafe-inline) is what makes this acceptable -- it blocks the injected-script
// path that would otherwise read it.
const TOKEN_KEY = "codesentry.token";
const SEV = ["critical", "high", "medium", "low", "info"];

function getToken() { try { return sessionStorage.getItem(TOKEN_KEY); } catch (e) { return null; } }
function setToken(t) { try { sessionStorage.setItem(TOKEN_KEY, t); } catch (e) {} }
function clearToken() { try { sessionStorage.removeItem(TOKEN_KEY); } catch (e) {} }

function el(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text !== undefined && text !== null) n.textContent = String(text);
  return n;
}

function svg(tag, attrs) {
  const n = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const k in attrs) n.setAttribute(k, String(attrs[k]));
  return n;
}

async function api(path, options) {
  const opts = options || {};
  const headers = Object.assign({}, opts.headers || {});
  const token = getToken();
  if (token) headers["Authorization"] = "Bearer " + token;
  if (opts.body) headers["Content-Type"] = "application/json";

  const res = await fetch(path, Object.assign({}, opts, { headers: headers }));
  let data = null;
  try { data = await res.json(); } catch (e) { data = null; }

  if (res.status === 401) {
    clearToken();
    if (location.pathname !== "/login") location.href = "/login";
    throw new Error("unauthenticated");
  }
  if (!res.ok) {
    const err = new Error((data && data.detail) || ("HTTP " + res.status));
    err.status = res.status;
    err.detail = data && data.detail;
    throw err;
  }
  return data;
}

function signOutButton() {
  const btn = document.getElementById("signout");
  if (btn) btn.addEventListener("click", () => { clearToken(); location.href = "/login"; });
}

function severityColour(sev) {
  const v = getComputedStyle(document.documentElement).getPropertyValue("--" + sev);
  return (v || "").trim() || "#6b7689";
}
function gradeColour(g) {
  return { A: "#3ddc84", B: "#3ddc84", C: "#f5c451", D: "#ff8a5b", F: "#ff5d5d" }[g] || "#6b7689";
}

function toast(message) {
  const t = el("div", "toast", message);
  document.body.appendChild(t);
  setTimeout(() => t.remove(), 2200);
}

async function copyText(text, label) {
  try {
    await navigator.clipboard.writeText(text);
    toast((label || "Copied") + " to clipboard");
  } catch (e) {
    // Clipboard API needs a secure context; fall back for plain http.
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    try { document.execCommand("copy"); toast((label || "Copied") + " to clipboard"); }
    catch (e2) { toast("Could not copy"); }
    ta.remove();
  }
}

// ---------------------------------------------------------------------------
// Agent fix prompts.
//
// A report you have to hand-translate into an edit does not get acted on. These
// build a prompt you can paste straight into an agentic IDE.
//
// Two deliberate choices:
//   * The exact file, line and rule id are included, so the agent does not have
//     to guess which occurrence is meant.
//   * The agent is told to push back if the finding looks wrong. Several rules
//     are low-confidence heuristics, and an agent that "fixes" a false positive
//     by silently rewriting correct code is worse than no fix at all.
// ---------------------------------------------------------------------------
function fixPrompt(f, target) {
  const lines = [];
  lines.push("Fix one security finding reported by CodeSentry.");
  lines.push("");
  if (target) lines.push("Repository: " + target);
  lines.push("File: " + (f.file || "(repository-level)"));
  if (f.line) lines.push("Line: " + f.line);
  lines.push("Rule: " + f.rule_id + (f.cwe ? " (" + f.cwe + ")" : ""));
  lines.push("Severity: " + f.severity + " | Confidence: " + f.confidence);
  lines.push("");
  lines.push("## Finding");
  lines.push(f.title);
  if (f.message) { lines.push(""); lines.push(f.message); }
  if (f.excerpt) {
    lines.push("");
    lines.push("Offending line (secrets already redacted):");
    lines.push("```");
    lines.push(f.excerpt);
    lines.push("```");
  }
  if (f.suggestion) { lines.push(""); lines.push("## Recommended fix"); lines.push(f.suggestion); }
  lines.push("");
  lines.push("## What to do");
  lines.push("1. Open the file at the line above and read the surrounding code.");
  lines.push("2. Apply the minimal fix. Do not reformat or refactor unrelated code.");
  lines.push("3. If this is a false positive, do NOT edit the code. Reply with one");
  lines.push("   sentence explaining why it is safe.");
  if (f.confidence === "low") {
    lines.push("4. This finding is LOW confidence, so verify it is real before editing.");
  }
  if (f.category === "secret") {
    lines.push("");
    lines.push("NOTE: a committed credential is not fixed by deleting the line. The old");
    lines.push("blob stays readable in git history. Rotate the credential at the provider");
    lines.push("first, then move it to an environment variable.");
  }
  return lines.join("\n");
}

function bulkPrompt(result, target) {
  const findings = result.findings || [];
  const lines = [];
  lines.push("Fix the security findings below, reported by CodeSentry.");
  lines.push("");
  lines.push("Repository: " + (target || "(local)"));
  lines.push("Grade: " + result.grade + " | Risk: " + result.risk_score + "/100 | " +
             findings.length + " finding(s)");
  lines.push("");
  lines.push("Work highest severity first. For each one: apply the minimal fix, or");
  lines.push("state in one sentence why it is a false positive and leave the code alone.");
  lines.push("Do not reformat unrelated code. Low-confidence findings are heuristics --");
  lines.push("verify before editing.");
  lines.push("");
  SEV.forEach((sev) => {
    const group = findings.filter((f) => f.severity === sev);
    if (!group.length) return;
    lines.push("## " + sev.toUpperCase() + " (" + group.length + ")");
    lines.push("");
    group.forEach((f, i) => {
      lines.push((i + 1) + ". [" + f.rule_id + "] " + f.title);
      lines.push("   Location: " + (f.file || "(repository)") + (f.line ? ":" + f.line : ""));
      lines.push("   Confidence: " + f.confidence);
      if (f.excerpt) lines.push("   Code: " + f.excerpt);
      if (f.suggestion) lines.push("   Fix: " + f.suggestion);
      lines.push("");
    });
  });
  const secrets = findings.filter((f) => f.category === "secret");
  if (secrets.length) {
    lines.push("## Important");
    lines.push("This report contains " + secrets.length + " credential finding(s). Deleting the");
    lines.push("line does not remediate them -- the value stays readable in git history.");
    lines.push("Rotate each credential at its provider, then load it from the environment.");
  }
  return lines.join("\n");
}

// PWA install prompt. Captured because the browser only fires it once.
let installEvent = null;
window.addEventListener("beforeinstallprompt", (e) => {
  e.preventDefault();
  installEvent = e;
  const btn = document.getElementById("install");
  if (btn) {
    btn.hidden = false;
    btn.addEventListener("click", async () => {
      if (!installEvent) return;
      installEvent.prompt();
      await installEvent.userChoice;
      installEvent = null;
      btn.hidden = true;
    });
  }
});

if ("serviceWorker" in navigator && location.protocol === "https:" ||
    (("serviceWorker" in navigator) && location.hostname === "127.0.0.1") ||
    (("serviceWorker" in navigator) && location.hostname === "localhost")) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  });
}
"""

LOGIN_JS = _SHARED_JS + r"""
// Build the Supabase authorize URL and hand off. No third-party script involved.
const box = document.getElementById("loginbox");
const link = document.getElementById("google");
if (box && link) {
  const base = (box.dataset.supabaseUrl || "").replace(/\/$/, "");
  const redirect = location.origin + "/auth/callback";
  link.href = base + "/auth/v1/authorize?provider=google&redirect_to=" +
              encodeURIComponent(redirect);
}
"""

CALLBACK_JS = _SHARED_JS + r"""
// Supabase returns tokens in the URL fragment, which is never sent to the server.
(function () {
  const msg = document.getElementById("cbmsg");
  const hash = location.hash.startsWith("#") ? location.hash.slice(1) : location.hash;
  const params = new URLSearchParams(hash);
  const token = params.get("access_token");
  const error = params.get("error_description") || params.get("error");

  if (error) { msg.textContent = "Sign-in failed: " + error; return; }
  if (!token) { msg.textContent = "No token returned. Try signing in again."; return; }

  setToken(token);
  // Drop the fragment so the token does not linger in history or on a shared screen.
  history.replaceState(null, "", "/auth/callback");
  location.href = "/";
})();
"""


APP_JS = _SHARED_JS + r"""
const main = document.getElementById("main");
const authEnabled = main && main.dataset.auth === "true";
const gate = document.getElementById("gate");
const views = document.getElementById("views");
const TITLES = {
  scan: ["New review", "Point it at a repository"],
  result: ["Findings", ""],
  analytics: ["Analytics", "Breakdown of the current result"],
  history: ["History", "Every scan in this session"],
  rules: ["Rules", "Every detection rule"]
};

let current = { id: null, job: null };
let filters = new Set(SEV);
let pollTimer = null;

function panel(name) { return document.querySelector('[data-panel="' + name + '"]'); }

function show(name) {
  document.querySelectorAll(".nav button[data-view]").forEach((b) =>
    b.setAttribute("aria-current", String(b.dataset.view === name)));
  document.querySelectorAll("[data-panel]").forEach((p) =>
    p.hidden = p.dataset.panel !== name);
  const t = TITLES[name] || ["", ""];
  document.getElementById("pagetitle").textContent = t[0];
  document.getElementById("pagesub").textContent = t[1];
  if (name === "history") loadHistory();
  if (name === "rules") loadRules();
  if (name === "analytics") renderAnalytics();
}

/* ======================================================== boot */

async function boot() {
  signOutButton();
  document.querySelectorAll(".nav button[data-view]").forEach((b) =>
    b.addEventListener("click", () => show(b.dataset.view)));

  if (!authEnabled) {
    views.hidden = false;
    renderScanForm();
    show("scan");
    loadHealth();
    loadHistory();
    return;
  }

  if (!getToken()) { location.href = "/login"; return; }

  let me;
  try { me = await api("/api/me"); } catch (e) { return; }
  const user = me.user;
  const who = document.getElementById("who");
  if (who) who.textContent = user.email;
  if (user.is_admin) {
    const al = document.getElementById("adminlink");
    if (al) al.hidden = false;
  }

  if (user.status !== "approved") { renderPending(user); return; }

  views.hidden = false;
  renderScanForm();
  show("scan");
  loadHistory();
}

function renderPending(user) {
  const heading = { pending: "Awaiting approval", rejected: "Request declined",
                    suspended: "Account suspended" }[user.status] || "No access";
  const body = {
    pending: "Your account has been created and is waiting for an administrator to " +
             "approve it. You will be able to run reviews as soon as it is approved.",
    rejected: "An administrator declined this access request.",
    suspended: "An administrator has suspended this account."
  }[user.status] || "This account cannot use the scanner.";

  const card = el("div", "card");
  card.appendChild(el("h3", null, heading));
  card.appendChild(el("p", "muted", body));
  card.appendChild(el("p", "hint", "Signed in as " + user.email));
  gate.replaceChildren(card);
  gate.hidden = false;
  views.hidden = true;
}

async function loadHealth() {
  try {
    const h = await api("/api/health");
    const s = document.getElementById("llmstate");
    if (s) s.textContent = "v" + (h.version || "");
  } catch (e) {}
}

/* ======================================================== scan form */

function renderScanForm() {
  const host = panel("scan");
  const card = el("div", "card");

  const form = el("form", "field");
  form.autocomplete = "off";
  const input = el("input");
  input.type = "text";
  input.id = "ask";
  input.required = true;
  input.placeholder = "github.com/owner/repo  -  or describe it in plain English";
  const submit = el("button", "primary", "Review");
  submit.type = "submit";
  submit.id = "go";
  form.appendChild(input);
  form.appendChild(submit);
  form.addEventListener("submit", onSubmit);
  card.appendChild(form);

  const chips = el("div", "chips");
  chips.appendChild(el("span", "muted", "Try:"));
  [["github.com/OWASP/NodeGoat", "a vulnerable demo app"],
   ["scan github.com/gitleaks/gitleaks, high and above", "severity filter"],
   ["check github.com/digininja/DVWA for secrets and pii", "focus areas"]
  ].forEach(([q, label]) => {
    const b = el("button", null, label);
    b.type = "button";
    b.addEventListener("click", () => { input.value = q; input.focus(); });
    chips.appendChild(b);
  });
  card.appendChild(chips);

  const adv = el("details", "adv");
  adv.appendChild(el("summary", null, "Options"));
  const tg = el("div", "toggles");
  [["static", "static tools", "ruff, bandit, semgrep"],
   ["history", "git history", "commits + deleted blobs"],
   ["llm", "LLM pass", "optional"]
  ].forEach(([id, label, note]) => {
    const l = el("label");
    const cb = el("input");
    cb.type = "checkbox";
    cb.id = id;
    cb.checked = true;
    l.appendChild(cb);
    l.appendChild(document.createTextNode(label + " "));
    l.appendChild(el("em", null, "(" + note + ")"));
    tg.appendChild(l);
  });
  adv.appendChild(tg);
  card.appendChild(adv);

  card.appendChild(el("p", "hint",
    "Public repositories on github, gitlab, bitbucket, codeberg or sr.ht. " +
    "Nothing is executed - the repository is cloned, read, and deleted."));

  host.replaceChildren(card);
  const live = el("div");
  live.id = "live";
  live.setAttribute("aria-live", "polite");
  host.appendChild(live);
}

function progressCard(text, stage) {
  const card = el("div", "card");
  const line = el("div", "muted");
  line.appendChild(el("span", "spinner"));
  line.appendChild(document.createTextNode(text));
  card.appendChild(line);

  const order = ["acquiring repository", "reading files", "analysing", "complete"];
  const at = order.indexOf(stage);
  const list = el("div", "stages");
  order.forEach((s, i) => {
    const done = at >= 0 && i <= at;
    list.appendChild(el("div", done ? "on" : null, (done ? "\u25CF " : "\u25CB ") + s));
  });
  card.appendChild(list);
  return card;
}

async function onSubmit(e) {
  e.preventDefault();
  if (pollTimer) { clearTimeout(pollTimer); pollTimer = null; }
  const text = document.getElementById("ask").value.trim();
  if (!text) return;
  const go = document.getElementById("go");
  const live = document.getElementById("live");
  go.disabled = true;
  live.replaceChildren(progressCard("Interpreting request\u2026", ""));

  let plan = null;
  try {
    plan = await api("/api/ask", { method: "POST", body: JSON.stringify({ request: text }) });
  } catch (err) { /* fall through to a plain URL scan */ }

  const body = {
    url: (plan && plan.url) ? plan.url : text,
    include_static: document.getElementById("static").checked,
    include_history: document.getElementById("history").checked,
    include_llm: document.getElementById("llm").checked
  };
  if (plan) {
    if (plan.min_severity) body.min_severity = plan.min_severity;
    if (plan.include_static === false) body.include_static = false;
    if (plan.include_history === false) body.include_history = false;
    if (plan.include_llm === false) body.include_llm = false;
  }

  const shell = progressCard("Starting\u2026", "");
  if (plan && plan.plan) shell.appendChild(el("div", "plan", plan.plan));
  live.replaceChildren(shell);

  try {
    const res = await api("/api/scans", { method: "POST", body: JSON.stringify(body) });
    poll(res.id);
  } catch (err) {
    live.replaceChildren(errorCard(err.message || "Could not start the scan."));
    go.disabled = false;
  }
}

function errorCard(message) {
  const card = el("div", "card");
  card.appendChild(el("div", "err", message));
  return card;
}

async function poll(id) {
  const live = document.getElementById("live");
  let job;
  try { job = await api("/api/scans/" + encodeURIComponent(id)); }
  catch (err) {
    if (live) live.replaceChildren(errorCard(err.message || "Lost contact with the server."));
    document.getElementById("go").disabled = false;
    return;
  }

  if (job.status === "queued" || job.status === "running") {
    if (live) live.replaceChildren(progressCard(
      job.label + " \u2014 " + job.elapsed_seconds + "s", job.stage));
    pollTimer = setTimeout(() => poll(id), 900);
    return;
  }

  document.getElementById("go").disabled = false;
  if (job.status === "error") {
    if (live) live.replaceChildren(errorCard(job.error || "Scan failed."));
    return;
  }
  if (live) live.replaceChildren();
  current = { id: id, job: job };
  filters = new Set(SEV);
  renderResult();
  show("result");
  loadHistory();
}

/* ======================================================== result */

function counts() {
  const j = current.job || {};
  if (j.counts) return j.counts;
  const out = {};
  SEV.forEach((s) => out[s] = 0);
  ((j.result || {}).findings || []).forEach((f) => out[f.severity]++);
  return out;
}

function renderResult() {
  const host = panel("result");
  const job = current.job;
  if (!job) {
    const c = el("div", "card");
    const e = el("div", "empty");
    e.appendChild(el("div", "big", "\u25A6"));
    e.appendChild(el("b", null, "No review yet"));
    e.appendChild(el("div", null, "Start one from New review."));
    c.appendChild(e);
    host.replaceChildren(c);
    return;
  }

  const r = job.result || {};
  const c = counts();
  const total = (r.findings || []).length;
  const grade = job.grade || r.grade || "?";
  const risk = job.risk_score != null ? job.risk_score : r.risk_score;
  const stats = r.stats || {};

  const t = document.getElementById("t-find");
  if (t) t.textContent = total ? String(total) : "";

  const nodes = [];

  // --- scoreboard
  const head = el("div", "card");
  const board = el("div", "scoreboard");
  board.appendChild(donut(c, total, grade));

  const legend = el("div", "legend");
  SEV.forEach((s) => {
    const n = c[s] || 0;
    if (!n) return;
    const row = el("div");
    const i = el("i");
    i.style.background = severityColour(s);
    row.appendChild(i);
    row.appendChild(el("span", null, s));
    row.appendChild(el("span", "n", n));
    legend.appendChild(row);
  });
  if (!total) legend.appendChild(el("div", "ok", "No findings"));
  board.appendChild(legend);

  const meta = el("div");
  meta.style.flex = "1";
  meta.style.minWidth = "180px";
  meta.appendChild(el("h3", null, job.label || "scan"));
  meta.appendChild(el("div", "muted",
    "risk " + (risk != null ? risk : "-") + "/100  \u00b7  " +
    (stats.files_scanned != null ? stats.files_scanned + " files  \u00b7  " : "") +
    (stats.commits_scanned != null ? stats.commits_scanned + " commits  \u00b7  " : "") +
    (stats.duration_seconds != null ? stats.duration_seconds + "s" : "")));

  const acts = el("div", "acts");
  const bulk = el("button", "primary sm", "Copy fix prompt for agent");
  bulk.type = "button";
  bulk.title = "Paste into Kiro, Cursor, Claude Code or any agentic IDE";
  bulk.addEventListener("click", () =>
    copyText(bulkPrompt(r, job.label), "Agent prompt"));
  acts.appendChild(bulk);
  [["markdown", "Markdown"], ["sarif", "SARIF"], ["json", "JSON"]].forEach(([fmt, name]) => {
    const b = el("button", "sm", name);
    b.type = "button";
    b.addEventListener("click", () => download(current.id, fmt));
    acts.appendChild(b);
  });
  meta.appendChild(acts);
  board.appendChild(meta);
  head.appendChild(board);

  if (r.analyzers_skipped && Object.keys(r.analyzers_skipped).length) {
    const det = el("details", "adv");
    det.appendChild(el("summary", null,
      Object.keys(r.analyzers_skipped).length + " analyser(s) skipped"));
    Object.keys(r.analyzers_skipped).forEach((k) =>
      det.appendChild(el("div", "muted", k + " \u2014 " + r.analyzers_skipped[k])));
    head.appendChild(det);
  }
  nodes.push(head);

  if (!total) {
    const c2 = el("div", "card");
    const e = el("div", "empty");
    e.appendChild(el("div", "big ok", "\u2713"));
    e.appendChild(el("b", null, "Clean"));
    e.appendChild(el("div", null, "Nothing at or above the configured severity."));
    c2.appendChild(e);
    nodes.push(c2);
    host.replaceChildren(...nodes);
    return;
  }

  // --- findings
  const body = el("div", "card");
  const fl = el("div", "filters");
  SEV.forEach((s) => {
    const n = c[s] || 0;
    if (!n) return;
    const b = el("button", null, n + " " + s);
    b.type = "button";
    b.style.color = severityColour(s);
    b.style.borderColor = severityColour(s);
    b.setAttribute("aria-pressed", "true");
    b.addEventListener("click", () => {
      if (filters.has(s)) filters.delete(s); else filters.add(s);
      b.setAttribute("aria-pressed", String(filters.has(s)));
      paintGroups(body, r, job.label);
    });
    fl.appendChild(b);
  });
  body.appendChild(fl);
  const holder = el("div");
  holder.dataset.groups = "1";
  body.appendChild(holder);
  paintGroups(body, r, job.label);
  nodes.push(body);

  host.replaceChildren(...nodes);
}

function donut(c, total, grade) {
  const size = 132, stroke = 13, r = (size - stroke) / 2, cx = size / 2;
  const circ = 2 * Math.PI * r;
  const s = svg("svg", { width: size, height: size, viewBox: "0 0 " + size + " " + size,
                         class: "donut" });
  const g = svg("g", { transform: "rotate(-90 " + cx + " " + cx + ")" });
  g.appendChild(svg("circle", { cx: cx, cy: cx, r: r, fill: "none",
    stroke: "var(--surface-3)", "stroke-width": stroke }));

  let offset = 0;
  if (total > 0) {
    SEV.forEach((sev) => {
      const n = c[sev] || 0;
      if (!n) return;
      const len = (n / total) * circ;
      const arc = svg("circle", {
        cx: cx, cy: cx, r: r, fill: "none", stroke: severityColour(sev),
        "stroke-width": stroke, "stroke-linecap": "butt",
        "stroke-dasharray": len + " " + (circ - len),
        "stroke-dashoffset": -offset
      });
      g.appendChild(arc);
      offset += len;
    });
  }
  s.appendChild(g);

  const letter = svg("text", { x: cx, y: cx + 2, "text-anchor": "middle",
    "dominant-baseline": "middle", fill: gradeColour(grade), class: "g" });
  letter.textContent = grade;
  s.appendChild(letter);
  const cap = svg("text", { x: cx, y: cx + 24, "text-anchor": "middle",
    "dominant-baseline": "middle", class: "s" });
  cap.textContent = "GRADE";
  s.appendChild(cap);
  return s;
}

function paintGroups(card, r, target) {
  const holder = card.querySelector("[data-groups]");
  if (!holder) return;
  const out = [];
  SEV.forEach((sev) => {
    if (!filters.has(sev)) return;
    const items = (r.findings || []).filter((f) => f.severity === sev);
    if (!items.length) return;
    const g = el("div", "group");
    const h = el("h4", null, sev + " \u00b7 " + items.length);
    h.style.color = severityColour(sev);
    g.appendChild(h);
    items.forEach((f) => g.appendChild(findingNode(f, target)));
    out.push(g);
  });
  if (!out.length) out.push(el("div", "empty", "Nothing matches the selected filters."));
  holder.replaceChildren(...out);
}

function findingNode(f, target) {
  const d = el("div", "finding");
  d.style.borderLeftColor = severityColour(f.severity);

  const t = el("div", "t");
  const p = el("span", "pill", f.severity);
  p.style.color = severityColour(f.severity);
  p.style.border = "1px solid " + severityColour(f.severity);
  t.appendChild(p);
  // textContent, never innerHTML: titles and paths come from scanned repositories.
  t.appendChild(el("h5", null, f.title));
  t.appendChild(el("span", "rule", f.rule_id));
  d.appendChild(t);

  d.appendChild(el("div", "loc",
    (f.file ? f.file + (f.line ? ":" + f.line : "") : "(repository)") +
    "   \u00b7   " + f.confidence + " confidence   \u00b7   " + (f.analyzer || "")));

  if (f.excerpt) d.appendChild(el("pre", null, f.excerpt));

  if (f.message) {
    const first = f.message.split("\n")[0];
    const msg = el("p", "msg", first);
    d.appendChild(msg);
    if (f.message.length > first.length) {
      const more = el("button", "sm ghost", "Why this matters");
      more.type = "button";
      let open = false;
      more.addEventListener("click", () => {
        open = !open;
        msg.textContent = open ? f.message : first;
        more.textContent = open ? "Show less" : "Why this matters";
      });
      d.appendChild(more);
    }
  }

  if (f.suggestion) {
    const fix = el("p", "fix");
    fix.appendChild(el("b", null, "Fix: "));
    fix.appendChild(document.createTextNode(f.suggestion));
    d.appendChild(fix);
  }

  const acts = el("div", "acts");
  const copy = el("button", "sm", "Copy agent prompt");
  copy.type = "button";
  copy.title = "Paste into an agentic IDE to fix this one finding";
  copy.addEventListener("click", () => copyText(fixPrompt(f, target), "Agent prompt"));
  acts.appendChild(copy);
  if (f.file) {
    const cp = el("button", "sm ghost", "Copy path");
    cp.type = "button";
    cp.addEventListener("click", () =>
      copyText(f.file + (f.line ? ":" + f.line : ""), "Path"));
    acts.appendChild(cp);
  }
  d.appendChild(acts);
  return d;
}

async function download(id, fmt) {
  const token = getToken();
  const headers = token ? { Authorization: "Bearer " + token } : {};
  const res = await fetch("/api/scans/" + encodeURIComponent(id) + "/" + fmt, { headers });
  const text = await res.text();
  const blob = new Blob([text], { type: "text/plain" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = "codesentry-" + id + "." + (fmt === "markdown" ? "md" : fmt);
  a.click();
  URL.revokeObjectURL(url);
}

/* ======================================================== analytics */

function renderAnalytics() {
  const host = panel("analytics");
  const job = current.job;
  if (!job || !job.result) {
    const c = el("div", "card");
    const e = el("div", "empty");
    e.appendChild(el("div", "big", "\u25B2"));
    e.appendChild(el("b", null, "No data yet"));
    e.appendChild(el("div", null, "Run a review to see analytics."));
    c.appendChild(e);
    host.replaceChildren(c);
    return;
  }

  const r = job.result;
  const c = counts();
  const findings = r.findings || [];
  const nodes = [];

  const cards = el("div", "grid stats");
  [["Grade", job.grade || r.grade, gradeColour(job.grade || r.grade), ""],
   ["Risk score", (job.risk_score != null ? job.risk_score : r.risk_score) + "/100", "", ""],
   ["Findings", findings.length, "", ""],
   ["Files scanned", (r.stats || {}).files_scanned || 0, "", ""],
   ["Commits", (r.stats || {}).commits_scanned || 0, "", "git history"],
   ["Duration", ((r.stats || {}).duration_seconds || 0) + "s", "", ""]
  ].forEach(([k, v, colour, d]) => {
    const s = el("div", "stat");
    s.appendChild(el("div", "k", k));
    const val = el("div", "v", v);
    if (colour) val.style.color = colour;
    s.appendChild(val);
    if (d) s.appendChild(el("div", "d", d));
    cards.appendChild(s);
  });
  nodes.push(cards);

  const two = el("div", "grid two");
  two.style.marginTop = "16px";
  two.appendChild(barCard("By severity", SEV.map((s) => [s, c[s] || 0, severityColour(s)])));
  two.appendChild(barCard("By category", tally(findings, "category")));
  nodes.push(two);

  const two2 = el("div", "grid two");
  two2.style.marginTop = "16px";
  two2.appendChild(barCard("By analyser", tally(findings, "analyzer")));
  two2.appendChild(barCard("Top files", topFiles(findings)));
  nodes.push(two2);

  const rulesCard = el("div", "card");
  rulesCard.appendChild(headOf("Most frequent rules", "what to fix first"));
  const rt = tally(findings, "rule_id").slice(0, 12);
  rulesCard.appendChild(barBody(rt));
  nodes.push(rulesCard);

  host.replaceChildren(...nodes);
}

function headOf(title, sub) {
  const h = el("div", "card-head");
  h.appendChild(el("h3", null, title));
  if (sub) h.appendChild(el("span", "sub", sub));
  return h;
}

function tally(findings, key) {
  const map = {};
  findings.forEach((f) => {
    const k = f[key] || "unknown";
    map[k] = (map[k] || 0) + 1;
  });
  return Object.keys(map).sort((a, b) => map[b] - map[a])
    .map((k) => [k, map[k], severityColour("low")]);
}

function topFiles(findings) {
  const map = {};
  findings.forEach((f) => {
    if (!f.file) return;
    const k = f.file.split(" @ ")[0];
    map[k] = (map[k] || 0) + 1;
  });
  return Object.keys(map).sort((a, b) => map[b] - map[a]).slice(0, 8)
    .map((k) => [k, map[k], severityColour("high")]);
}

function barCard(title, rows) {
  const card = el("div", "card");
  card.appendChild(headOf(title, ""));
  card.appendChild(barBody(rows));
  return card;
}

function barBody(rows) {
  const live = rows.filter((r) => r[1] > 0);
  if (!live.length) return el("div", "muted", "Nothing to show.");
  const max = Math.max.apply(null, live.map((r) => r[1]));
  const wrap = el("div", "bars");
  live.forEach(([label, n, colour]) => {
    const row = el("div", "barrow");
    const l = el("div", "lbl", label);
    l.title = label;
    row.appendChild(l);
    const track = el("div", "track");
    const fill = el("div", "fill");
    fill.style.width = Math.max(2, (n / max) * 100) + "%";
    fill.style.background = colour;
    track.appendChild(fill);
    row.appendChild(track);
    row.appendChild(el("div", "num", n));
    wrap.appendChild(row);
  });
  return wrap;
}

/* ======================================================== history */

async function loadHistory() {
  const host = panel("history");
  let data;
  try { data = await api("/api/scans"); }
  catch (e) { if (host) host.replaceChildren(errorCard(e.message)); return; }

  const scans = data.scans || [];
  const tally = document.getElementById("t-hist");
  if (tally) tally.textContent = scans.length ? String(scans.length) : "";
  if (!host) return;

  const card = el("div", "card");
  if (!scans.length) {
    const e = el("div", "empty");
    e.appendChild(el("div", "big", "\u21BB"));
    e.appendChild(el("b", null, "No scans yet"));
    e.appendChild(el("div", null, "Reviews you run will be listed here."));
    card.appendChild(e);
    host.replaceChildren(card);
    return;
  }

  card.appendChild(headOf(scans.length + " scan(s)", "select a row to reopen the report"));
  const wrap = el("div", "tablewrap");
  const table = el("table");
  const thead = el("thead");
  const hr = el("tr");
  ["Target", "Grade", "Risk", "Total", "Crit", "High", "Med", "Low", "Status", "When"]
    .forEach((h) => hr.appendChild(el("th", null, h)));
  thead.appendChild(hr);
  table.appendChild(thead);

  const tb = el("tbody");
  scans.forEach((s) => {
    const cc = s.counts || {};
    const tr = el("tr");
    tr.appendChild(el("td", "strong", s.target_label || s.label || "-"));
    const gd = el("td", "strong", s.grade || "-");
    if (s.grade) gd.style.color = gradeColour(s.grade);
    tr.appendChild(gd);
    tr.appendChild(el("td", "num", s.risk_score != null ? s.risk_score : "-"));
    tr.appendChild(el("td", "num", s.finding_count != null ? s.finding_count : "-"));
    ["critical", "high", "medium", "low"].forEach((sev) =>
      tr.appendChild(el("td", "num", pickCount(s, cc, sev))));
    const st = el("td", null, s.status || "-");
    if (s.status === "error") st.style.color = severityColour("critical");
    if (s.status === "done") st.style.color = severityColour("low");
    tr.appendChild(st);
    tr.appendChild(el("td", null, s.created_at
      ? new Date(s.created_at).toLocaleString()
      : (s.elapsed_seconds != null ? s.elapsed_seconds + "s" : "-")));

    if (s.status === "done" && s.id) {
      tr.className = "clickable";
      tr.tabIndex = 0;
      const open = () => reopen(s.id);
      tr.addEventListener("click", open);
      tr.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); }
      });
    }
    tb.appendChild(tr);
  });
  table.appendChild(tb);
  wrap.appendChild(table);
  card.appendChild(wrap);
  card.appendChild(el("p", "hint",
    "Results live in memory and expire. Only counts are persisted when a database " +
    "is configured - excerpts never are."));
  host.replaceChildren(card);
}

function pickCount(scan, counts, sev) {
  const k = "count_" + sev;
  if (scan[k] != null) return scan[k];
  if (counts[sev] != null) return counts[sev];
  return "-";
}

async function reopen(id) {
  try {
    const job = await api("/api/scans/" + encodeURIComponent(id));
    if (!job.result) { toast("That report has expired from memory"); return; }
    current = { id: id, job: job };
    filters = new Set(SEV);
    renderResult();
    show("result");
  } catch (e) { toast("Could not reopen: " + (e.detail || e.message)); }
}

/* ======================================================== rules */

let rulesCache = null;

async function loadRules() {
  const host = panel("rules");
  if (!host) return;
  if (!rulesCache) {
    try { rulesCache = await api("/api/rules"); }
    catch (e) { host.replaceChildren(errorCard(e.message)); return; }
  }
  const pat = rulesCache.insecure_patterns || [];
  const cred = rulesCache.credentials || [];
  const t = document.getElementById("t-rules");
  if (t) t.textContent = String(pat.length + cred.length);

  const nodes = [];
  const stats = el("div", "grid stats");
  [["Total rules", pat.length + cred.length],
   ["Pattern rules", pat.length],
   ["Credential rules", cred.length]
  ].forEach(([k, v]) => {
    const s = el("div", "stat");
    s.appendChild(el("div", "k", k));
    s.appendChild(el("div", "v", v));
    stats.appendChild(s);
  });
  nodes.push(stats);

  const card = el("div", "card");
  card.style.marginTop = "16px";
  card.appendChild(headOf("Insecure-pattern rules", "OWASP / CWE mapped"));
  const wrap = el("div", "tablewrap");
  const table = el("table");
  const thead = el("thead");
  const hr = el("tr");
  ["Rule", "Title", "Severity", "Conf", "CWE", "Languages"].forEach((h) =>
    hr.appendChild(el("th", null, h)));
  thead.appendChild(hr);
  table.appendChild(thead);
  const tb = el("tbody");
  pat.forEach((r) => {
    const tr = el("tr");
    tr.appendChild(el("td", "mono", r.rule_id));
    tr.appendChild(el("td", "strong", r.title));
    const sv = el("td", null, r.severity);
    sv.style.color = severityColour(r.severity);
    tr.appendChild(sv);
    tr.appendChild(el("td", null, r.confidence));
    tr.appendChild(el("td", "mono", r.cwe || "-"));
    tr.appendChild(el("td", null, (r.languages || []).join(", ") || "all"));
    tb.appendChild(tr);
  });
  table.appendChild(tb);
  wrap.appendChild(table);
  card.appendChild(wrap);
  nodes.push(card);

  const card2 = el("div", "card");
  card2.appendChild(headOf("Credential rules", "vendor token formats"));
  const wrap2 = el("div", "tablewrap");
  const t2 = el("table");
  const th2 = el("thead");
  const hr2 = el("tr");
  ["Rule", "Title", "Severity"].forEach((h) => hr2.appendChild(el("th", null, h)));
  th2.appendChild(hr2);
  t2.appendChild(th2);
  const tb2 = el("tbody");
  cred.forEach((r) => {
    const tr = el("tr");
    tr.appendChild(el("td", "mono", r.rule_id));
    tr.appendChild(el("td", "strong", r.title));
    const sv = el("td", null, r.severity);
    sv.style.color = severityColour(r.severity);
    tr.appendChild(sv);
    tb2.appendChild(tr);
  });
  t2.appendChild(tb2);
  wrap2.appendChild(t2);
  card2.appendChild(wrap2);
  nodes.push(card2);

  host.replaceChildren(...nodes);
}

boot();
"""


ADMIN_JS = _SHARED_JS + r"""
const gate = document.getElementById("gate");
const view = document.getElementById("adminview");
const panelEl = document.getElementById("panel");
const TAB_TITLES = { pending: "Approvals", users: "Users", scans: "Scans", audit: "Audit log" };
let currentTab = "pending";

async function boot() {
  signOutButton();
  if (!getToken()) { location.href = "/login"; return; }

  let me;
  try { me = await api("/api/me"); } catch (e) { return; }
  const user = me.user;
  document.getElementById("who").textContent = user.email;

  if (!user.is_admin) {
    const card = el("div", "card");
    card.appendChild(el("h3", null, "Administrator access required"));
    card.appendChild(el("p", "muted", "This account is not an administrator."));
    card.appendChild(el("p", "hint", "Signed in as " + user.email));
    gate.replaceChildren(card);
    gate.hidden = false;
    return;
  }

  view.hidden = false;
  document.querySelectorAll(".nav button[data-tab]").forEach((b) =>
    b.addEventListener("click", () => selectTab(b.dataset.tab)));
  await loadStats();
  await selectTab("pending");
}

function selectTab(name) {
  currentTab = name;
  document.querySelectorAll(".nav button[data-tab]").forEach((b) =>
    b.setAttribute("aria-current", String(b.dataset.tab === name)));
  document.getElementById("pagetitle").textContent = TAB_TITLES[name] || "";
  if (name === "pending") return loadPending();
  if (name === "users") return loadUsers();
  if (name === "scans") return loadScans();
  return loadAudit();
}

async function loadStats() {
  const host = document.getElementById("stats");
  let s;
  try { s = await api("/api/admin/stats"); } catch (e) { return; }
  const by = s.users_by_status || {};
  const pendingTally = document.getElementById("t-pending");
  if (pendingTally) pendingTally.textContent = by.pending ? String(by.pending) : "";

  const cells = [
    ["Users", s.users_total, ""],
    ["Pending", by.pending || 0, by.pending ? "needs review" : ""],
    ["Approved", by.approved || 0, ""],
    ["Scans", s.scans_total, ""],
    ["Findings", s.findings_total, ""],
    ["Critical", s.critical_total, ""]
  ];
  host.replaceChildren(...cells.map(([k, v, d]) => {
    const div = el("div", "stat");
    div.appendChild(el("div", "k", k));
    const val = el("div", "v", v);
    if (k === "Critical" && v > 0) val.style.color = severityColour("critical");
    if (k === "Pending" && v > 0) val.style.color = "var(--warn)";
    div.appendChild(val);
    if (d) div.appendChild(el("div", "d", d));
    return div;
  }));
}

function headOf(title, sub) {
  const h = el("div", "card-head");
  h.appendChild(el("h3", null, title));
  if (sub) h.appendChild(el("span", "sub", sub));
  return h;
}

function table(headers, rows) {
  const wrap = el("div", "tablewrap");
  const t = el("table");
  const thead = el("thead");
  const hr = el("tr");
  headers.forEach((h) => hr.appendChild(el("th", null, h)));
  thead.appendChild(hr);
  t.appendChild(thead);
  const tb = el("tbody");
  rows.forEach((r) => tb.appendChild(r));
  t.appendChild(tb);
  wrap.appendChild(t);
  return wrap;
}

function userCell(u) {
  const td = el("td", "strong");
  if (u.avatar_url) {
    const img = document.createElement("img");
    img.className = "avatar";
    img.src = u.avatar_url;
    img.alt = "";
    img.referrerPolicy = "no-referrer";
    td.appendChild(img);
  }
  td.appendChild(document.createTextNode(u.email || ""));
  if (u.full_name) td.appendChild(el("div", "muted", u.full_name));
  return td;
}

function statusPill(status) {
  const colour = { approved: "var(--ok)", pending: "var(--warn)",
                   rejected: "var(--critical)", suspended: "var(--critical)" }[status]
                 || "var(--text-3)";
  const p = el("span", "pill", status);
  p.style.color = colour;
  p.style.border = "1px solid " + colour;
  return p;
}

async function act(fn, label) {
  try { await fn(); }
  catch (e) { toast(label + " failed: " + (e.detail || e.message)); return; }
  toast(label + " done");
  await loadStats();
  await selectTab(currentTab);
}

async function loadPending() {
  const card = el("div", "card");
  let data;
  try { data = await api("/api/admin/pending"); }
  catch (e) { card.appendChild(el("div", "err", e.message)); panelEl.replaceChildren(card); return; }

  const users = data.pending || [];
  if (!users.length) {
    const e = el("div", "empty");
    e.appendChild(el("div", "big ok", "\u2713"));
    e.appendChild(el("b", null, "Queue is empty"));
    e.appendChild(el("div", null, "No accounts are waiting for approval."));
    card.appendChild(e);
    panelEl.replaceChildren(card);
    return;
  }

  card.appendChild(headOf(users.length + " awaiting approval",
    "an account cannot run any scan until approved"));
  const rows = users.map((u) => {
    const tr = el("tr");
    tr.appendChild(userCell(u));
    tr.appendChild(el("td", null,
      u.requested_at ? new Date(u.requested_at).toLocaleString() : "-"));
    const actions = el("td");
    const approve = el("button", "sm primary", "Approve");
    approve.type = "button";
    approve.addEventListener("click", () => act(
      () => api("/api/admin/users/" + u.id + "/status",
        { method: "POST", body: JSON.stringify({ status: "approved" }) }), "Approve"));
    const reject = el("button", "sm danger", "Reject");
    reject.type = "button";
    reject.style.marginLeft = "7px";
    reject.addEventListener("click", () => act(
      () => api("/api/admin/users/" + u.id + "/status",
        { method: "POST", body: JSON.stringify({ status: "rejected" }) }), "Reject"));
    actions.appendChild(approve);
    actions.appendChild(reject);
    tr.appendChild(actions);
    return tr;
  });
  card.appendChild(table(["User", "Requested", "Actions"], rows));
  panelEl.replaceChildren(card);
}

async function loadUsers() {
  const card = el("div", "card");
  let data;
  try { data = await api("/api/admin/users"); }
  catch (e) { card.appendChild(el("div", "err", e.message)); panelEl.replaceChildren(card); return; }

  const rows = (data.users || []).map((u) => {
    const tr = el("tr");
    tr.appendChild(userCell(u));
    const st = el("td");
    st.appendChild(statusPill(u.status));
    tr.appendChild(st);
    tr.appendChild(el("td", null, u.role));
    tr.appendChild(el("td", "num", u.total_scans != null ? u.total_scans : 0));
    tr.appendChild(el("td", "num", u.scans_today != null ? u.scans_today : 0));

    const qtd = el("td");
    const q = document.createElement("input");
    q.type = "number";
    q.min = "0";
    q.max = "10000";
    q.value = u.scan_quota_per_day != null ? u.scan_quota_per_day : 25;
    q.addEventListener("change", () => act(
      () => api("/api/admin/users/" + u.id + "/quota",
        { method: "POST", body: JSON.stringify({ scan_quota_per_day: Number(q.value) }) }),
      "Quota update"));
    qtd.appendChild(q);
    tr.appendChild(qtd);

    const actions = el("td");
    if (u.status === "approved") {
      const b = el("button", "sm danger", "Suspend");
      b.type = "button";
      b.addEventListener("click", () => act(
        () => api("/api/admin/users/" + u.id + "/status",
          { method: "POST", body: JSON.stringify({ status: "suspended" }) }), "Suspend"));
      actions.appendChild(b);
    } else {
      const b = el("button", "sm primary", "Approve");
      b.type = "button";
      b.addEventListener("click", () => act(
        () => api("/api/admin/users/" + u.id + "/status",
          { method: "POST", body: JSON.stringify({ status: "approved" }) }), "Approve"));
      actions.appendChild(b);
    }
    const role = el("button", "sm ghost", u.role === "admin" ? "Demote" : "Make admin");
    role.type = "button";
    role.style.marginLeft = "7px";
    role.addEventListener("click", () => act(
      () => api("/api/admin/users/" + u.id + "/role",
        { method: "POST",
          body: JSON.stringify({ role: u.role === "admin" ? "user" : "admin" }) }),
      "Role change"));
    actions.appendChild(role);
    tr.appendChild(actions);
    return tr;
  });

  card.appendChild(headOf("All users", "quota is scans per 24 hours"));
  card.appendChild(table(
    ["User", "Status", "Role", "Scans", "Today", "Quota", "Actions"], rows));
  card.appendChild(el("p", "hint",
    "You cannot change your own role or revoke your own access - that would lock " +
    "everyone out, since there is no self-service route back to admin."));
  panelEl.replaceChildren(card);
}

async function loadScans() {
  const card = el("div", "card");
  let data;
  try { data = await api("/api/admin/scans"); }
  catch (e) { card.appendChild(el("div", "err", e.message)); panelEl.replaceChildren(card); return; }

  const scans = data.scans || [];
  const rows = scans.map((s) => {
    const tr = el("tr");
    tr.appendChild(el("td", "strong", s.target_label));
    const gd = el("td", "strong", s.grade || "-");
    if (s.grade) gd.style.color = gradeColour(s.grade);
    tr.appendChild(gd);
    tr.appendChild(el("td", null, s.status));
    tr.appendChild(el("td", "num", s.finding_count));
    tr.appendChild(el("td", "num", s.count_critical));
    tr.appendChild(el("td", "num", s.count_high));
    tr.appendChild(el("td", null,
      s.created_at ? new Date(s.created_at).toLocaleString() : "-"));
    return tr;
  });
  card.appendChild(headOf(scans.length + " scan(s)", "across every user"));
  card.appendChild(table(
    ["Target", "Grade", "Status", "Findings", "Critical", "High", "When"], rows));
  card.appendChild(el("p", "hint",
    "Counts only. Excerpts, messages and matched values are never written to the " +
    "database - a scan result is a map of where a repository's secrets are, and " +
    "storing that would make this database a higher-value target than the code."));
  panelEl.replaceChildren(card);
}

async function loadAudit() {
  const card = el("div", "card");
  let data;
  try { data = await api("/api/admin/audit"); }
  catch (e) { card.appendChild(el("div", "err", e.message)); panelEl.replaceChildren(card); return; }

  const rows = (data.entries || []).map((a) => {
    const tr = el("tr");
    tr.appendChild(el("td", null,
      a.created_at ? new Date(a.created_at).toLocaleString() : "-"));
    tr.appendChild(el("td", "strong", a.actor_email || a.actor_id || "system"));
    tr.appendChild(el("td", "mono", a.action));
    tr.appendChild(el("td", "mono", a.subject_id || "-"));
    tr.appendChild(el("td", "muted", a.detail ? JSON.stringify(a.detail) : ""));
    return tr;
  });
  card.appendChild(headOf("Audit log", "append-only"));
  card.appendChild(table(["When", "Actor", "Action", "Subject", "Detail"], rows));
  card.appendChild(el("p", "hint",
    "No API path can modify or delete these rows, and there is no RLS policy that " +
    "permits it for any user role."));
  panelEl.replaceChildren(card);
}

boot();
"""
