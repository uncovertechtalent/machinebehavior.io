#!/usr/bin/env python3
"""Conformity run, site tier. Reusable across static sites.

Runs the mechanical checks over a site's published pages, derives a state per
requirement, writes an OSCAL-shaped run record, updates latest.json (history,
findings) and renders a public page. Standard library only; the rule scan
shells out to node (scan-runner.js next to this file).

Usage:
  run.py --root <site root> --config <site-tier.json> --requirements <requirements.json>
         --out <dir for latest.json, index.html, runs/> [--trigger push|schedule|workflow_dispatch|manual]
         [--git-dir <repo>] [--sha <commit>] [--runner <image>] [--dry-run [--private-terms <file>]]
Exit codes: 0 written (overall in <out>/.result), 1 private.terms hits (dry run with --private-terms),
2 --private-terms without --dry-run, 3 internal error, 4 placeholder gate.
"""
import argparse, datetime, fnmatch, hashlib, html, importlib.util, json, os, platform, re, subprocess, sys, uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
NOW = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
TS = NOW.strftime("%Y-%m-%dT%H:%M:%SZ")
ARGS = None
ROOT = CONF = OUT = None
REQ = SITE = None
PLACEHOLDER = None


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def git(*args):
    try:
        return subprocess.run(["git", *args], cwd=ARGS.git_dir or ROOT, capture_output=True, text=True, check=True).stdout.strip()
    except Exception:
        return ""


def rel(p):
    return os.path.relpath(p, ROOT)


def excluded(relpath):
    for x in SITE.get("pages_excluded_from_scan", []):
        if x.endswith("/") and (relpath.startswith(x) or ("/" + x) in ("/" + relpath)):
            return True
        if relpath == x:
            return True
    return False


REDIRECT_SENTINEL = "<!-- mb:redirect -->"


def redirect_from_paths():
    """The `from` URLs in site/redirects.yml (ADR-0038), read with the site's own scripts/mini_yaml.py so the gate
    and scripts/build_redirects.py use one parser and cannot disagree about which paths are redirects. No file: an
    empty set (every stub is then scanned and fails). File present but mini_yaml missing or the file unparseable: a
    loud failure, never a silent empty, so a broken or renamed loader cannot quietly change what the gate treats as a
    redirect. This shared action reads scripts/mini_yaml.py when the site has one, so a change to that file changes
    gate behaviour."""
    f = ROOT / "site" / "redirects.yml"
    if not f.exists():
        return set()
    mp = ROOT / "scripts" / "mini_yaml.py"
    if not mp.exists():
        raise RuntimeError(f"{f} exists but {mp} is not importable: no such file")
    spec = importlib.util.spec_from_file_location("site_mini_yaml", mp)
    mini_yaml = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(mini_yaml)
    except Exception as e:
        raise RuntimeError(f"{f} exists but {mp} is not importable: {e}")
    try:
        doc = mini_yaml.load_file(str(f))
    except Exception as e:
        raise RuntimeError(f"{f} did not parse: {e}")
    return {r["from"] for r in (doc or {}).get("redirects") or [] if isinstance(r, dict) and "from" in r}


def is_redirect_stub(p, from_paths):
    """A redirect stub (scripts/build_redirects.py, ADR-0038) is skipped from the page scan only when its path is a
    `from` in site/redirects.yml AND the file carries the stub shape: the sentinel, robots noindex, and a canonical.
    A sentinel at a path not listed in redirects.yml is a real page masking itself, so it is NOT skipped and the scan
    still covers it (and fails it as missing from the sitemap)."""
    if page_url(p) not in from_paths:
        return False
    try:
        head = p.read_text(encoding="utf-8", errors="replace")[:2000]
    except OSError:
        return False
    return REDIRECT_SENTINEL in head and "noindex" in head and "canonical" in head


def pages():
    """Published page files: every *.html under root (minus exclusions and listed redirect stubs) plus llms.txt and
    configured text files."""
    out = []
    from_paths = redirect_from_paths()
    for p in sorted(ROOT.rglob("*.html")):
        r = rel(p)
        if r.startswith(".") or "/." in r or excluded(r) or is_redirect_stub(p, from_paths):
            continue
        out.append(p)
    for extra in ["llms.txt"] + SITE.get("text_files", []):
        f = ROOT / extra
        if f.exists():
            out.append(f)
    return out


def page_url(p):
    """Site path of a page: x/index.html -> /x/, index.html -> /, a.html -> /a.html."""
    r = rel(p).replace(os.sep, "/")
    if r == "index.html":
        return "/"
    if r.endswith("/index.html"):
        return "/" + r[: -len("index.html")]
    return "/" + r


def html_pages():
    return [p for p in pages() if p.suffix == ".html"]


# ---------- checks ----------
def run_scanner(files):
    inp = json.dumps({"files": files, "tiers": SITE["tiers"]})
    proc = subprocess.run(["node", str(HERE / "scan-runner.js")], input=inp, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError("scan-runner failed: " + proc.stderr[:400])
    return json.loads(proc.stdout)


def check_rules():
    out = run_scanner([str(p) for p in pages()])
    block = [dict(h, file=rel(h["file"])) for h in out["hits"] if h["tier"] == "block"]
    warn = [dict(h, file=rel(h["file"])) for h in out["hits"] if h["tier"] == "warn"]
    fmt = lambda h: f"{h['file']}:{h['line']} {h['rule']} \"{h['snippet']}\""
    r_block = {"result": "pass" if not block else "fail",
               "detail": f"{len(block)} blocking-tier hits over {out['files']} published files; rules in blocking tier: " + (", ".join(r["name"] for r in out["rules"] if r["tier"] == "block") or "none"),
               "evidence": [fmt(h) for h in block], "hits": block}
    r_warn = {"result": "pass",
              "detail": f"{len(warn)} warning-tier hits logged with rule id, file, line and run; rules in warning tier: " + (", ".join(r["name"] for r in out["rules"] if r["tier"] == "warn") or "none"),
              "evidence": [fmt(h) for h in warn], "hits": warn}
    tested = {t["rule"] for t in SITE.get("false_positive_tests", [])}
    untested = [r["name"] for r in out["rules"] if r["tier"] == "block" and r["name"] not in tested]
    r_tests = {"result": "pass" if not untested else "fail",
               "detail": f"{len(tested)} rules with a recorded false-positive test (site config); blocking rules without one: {untested or 'none'}",
               "evidence": [f"{t['rule']}: {t['hits']} hits, {t['legitimate']} legitimate, {t['date']}, decision {t['decision']}" for t in SITE.get("false_positive_tests", [])], "hits": []}
    return r_block, r_warn, r_tests


def check_placeholders():
    hits = []
    for p in pages():
        text = re.sub(r"<[^>]+>", " ", p.read_text(errors="replace"))
        for m in PLACEHOLDER.finditer(text):
            hits.append({"file": rel(p), "snippet": m.group(0)[:60]})
    return {"result": "pass" if not hits else "fail", "detail": f"{len(hits)} placeholder patterns on {len(pages())} published files",
            "evidence": [f"{h['file']} \"{h['snippet']}\"" for h in hits], "hits": hits}


def check_predictions():
    hf = ROOT / SITE.get("predictions_hashes", "predictions/HASHES.txt")
    if not hf.exists():
        return {"result": "n/a", "detail": "this site publishes no prediction records", "evidence": [], "hits": []}
    listed = dict(re.findall(r"^(\S+\.txt)\s+sha256\s+([0-9a-f]{64})", hf.read_text(), re.M))
    bad, ok = [], []
    for name, h in listed.items():
        f = hf.parent / name
        if not f.exists():
            bad.append(f"{name}: file missing")
        elif sha256(f) != h:
            bad.append(f"{name}: sha256 differs from {hf.name}")
        else:
            ok.append(f"{name} {h[:8]}... matches")
    for u in [f.name for f in hf.parent.glob("*.txt") if f.name not in listed and f != hf]:
        bad.append(f"{u}: not listed in {hf.name}")
    return {"result": "pass" if not bad else "fail", "detail": f"{len(ok)} prediction files match their published hash; {len(bad)} problems",
            "evidence": ok + bad, "hits": [{"file": rel(hf.parent) + "/" + b.split(":")[0], "snippet": b} for b in bad]}


def check_site_consistency():
    base = SITE["base_url"].rstrip("/")
    sitemap = (ROOT / "sitemap.xml").read_text() if (ROOT / "sitemap.xml").exists() else None
    llms = (ROOT / "llms.txt").read_text() if (ROOT / "llms.txt").exists() else ""
    require_abs = SITE.get("require_root_absolute_links", False)
    fails, warns = [], []
    for p in html_pages():
        r = rel(p); url = page_url(p)
        if url == "/" and SITE.get("skip_home_in_sitemap_check"):
            pass
        if sitemap is not None and url not in SITE.get("sitemap_exempt", []) and (base + url) not in sitemap and (base + url.rstrip("/")) not in sitemap:
            (warns if SITE.get("sitemap_observation_only") else fails).append(f"{r}: missing from sitemap.xml ({url})")
        if url != "/" and (base + url) not in llms:
            warns.append(f"{r}: not listed in llms.txt")
        src = p.read_text(errors="replace")
        if not re.search(r'rel="?canonical"?', src):
            fails.append(f"{r}: no canonical link")
        for href in re.findall(r'href="([^"#]+)"', src):
            if href.startswith(("http", "data:", "mailto:", "tel:", "/")):
                if href.startswith("/") and href.endswith(".html") and not href.endswith("/index.html") and SITE.get("forbid_html_links", require_abs):
                    fails.append(f"{r}: internal .html link {href}")
                continue
            if require_abs:
                fails.append(f"{r}: relative link {href}")
    if sitemap is None:
        warns.append("no sitemap.xml")
    return {"result": "pass" if not fails else "fail", "detail": f"{len(html_pages())} pages checked; {len(fails)} failures, {len(warns)} observations",
            "evidence": fails + warns[:40], "hits": [{"file": f.split(":")[0], "snippet": f} for f in fails]}


def check_components():
    comp = {
        "site_commit": ARGS.sha or git("rev-parse", "HEAD") or "unknown",
        "site_commit_date": git("log", "-1", "--format=%cI") or "unknown",
        "rule_table": {"path": "action/rules/vestige-patterns.js", "sha256": sha256(HERE / "rules" / "vestige-patterns.js"), "source_commit": SITE["rule_table"].get("source_commit")},
        "requirements_json": {"sha256": sha256(Path(ARGS.requirements)), "version": REQ["version"]},
        "site_config": {"path": rel(Path(ARGS.config).resolve()) if str(Path(ARGS.config).resolve()).startswith(str(ROOT)) else str(ARGS.config), "sha256": sha256(Path(ARGS.config))},
        "scan_runner": {"sha256": sha256(HERE / "scan-runner.js")},
        "run_py": {"sha256": sha256(HERE / "run.py")},
        "compliance_checks": {f: sha256(HERE / "compliance" / f) for f in COMPLIANCE.values() if (HERE / "compliance" / f).exists()},
        "runtime": {"python": platform.python_version(), "node": subprocess.run(["node", "--version"], capture_output=True, text=True).stdout.strip(), "runner": ARGS.runner},
        "pages_hashed": {rel(p): sha256(p)[:16] for p in pages()},
    }
    vendored_ok = comp["rule_table"]["sha256"] == SITE["rule_table"]["sha256"]
    return {"result": "pass" if vendored_ok else "fail", "detail": f"{len(comp['pages_hashed'])} pages and {len(comp) - 1} component groups hashed; rule table {'matches' if vendored_ok else 'differs from'} the sha256 recorded in the site config",
            "evidence": [f"site commit {comp['site_commit'][:12]}", f"rule table sha256 {comp['rule_table']['sha256'][:12]}... (vestige-kit {comp['rule_table']['source_commit']})", f"requirements.json sha256 {comp['requirements_json']['sha256'][:12]}..."], "hits": [], "components": comp}


def check_triggers(history):
    gated = bool(SITE.get("deploy_gated"))
    push = {"result": "pass" if gated else "partial", "detail": f"this run: trigger={ARGS.trigger}; deploy gated by the conformity job: {gated} (since {SITE.get('deploy_gated_since')})", "evidence": [SITE.get("deploy_gated_note", "")], "hits": []}
    gate = {"result": "pass" if gated else "partial", "detail": "the deploy job runs only after this job passes" if gated else "deploy not gated: detection after serving", "evidence": [SITE.get("deploy_gated_note", "")], "hits": []}
    interval = SITE["schedule"]["interval_days"]
    sched = [h for h in history if h.get("trigger") == "schedule"] + ([{"ts": TS}] if ARGS.trigger == "schedule" else [])
    if sched:
        last = max(h["ts"] for h in sched)
        age = (NOW - datetime.datetime.strptime(last, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)).days
        res, detail = ("pass" if age <= interval else "fail"), f"last scheduled run {last}, {age} days ago; interval {interval} days (cron {SITE['schedule']['cron']})"
    else:
        res, detail = "pending", f"no scheduled run yet; cron {SITE['schedule']['cron']} every {interval} days is configured"
    return push, gate, {"result": res, "detail": detail, "evidence": [], "hits": []}


def check_page_label():
    label = SITE.get("self_assessment_label", "Self-assessment, not a certification")
    missing = []
    for p in html_pages():
        src = p.read_text(errors="replace")
        eyebrow = re.search(r'<div class="eyebrow">([^<]*)', src)
        head = (eyebrow.group(1) if eyebrow else "") + re.sub(r"<[^>]+>", " ", src[:1500])
        if "self-assessment" in head.lower() and "not a certification" not in src.lower() and rel(p) != "conformity/index.html":
            missing.append(f"{rel(p)}: says self-assessment near the top without the label \"{label}\"")
    return {"result": "pass" if not missing else "fail", "detail": f"pages that present themselves as a self-assessment carry the label \"{label}\": {len(missing)} missing", "evidence": missing, "hits": []}


def check_chrome():
    """Warning tier (Stefan, 2026-10-09): site chrome present and in step with the nav tree, no orphan pages,
    breadcrumb JSON-LD matching the visible trail, no colour values outside the design tokens. Enabled per site with
    site config key "chrome_checks"; never blocks (result "warn" when something is found)."""
    cfg = SITE.get("chrome_checks")
    if not cfg:
        na = {"result": "n/a", "detail": "chrome checks not enabled for this site", "evidence": [], "hits": []}
        return dict(na), dict(na), dict(na), dict(na)
    repo = Path(ARGS.git_dir or ROOT).resolve()
    script = repo / cfg.get("script", "scripts/site_chrome.py")
    differ, orphans, other = [], [], []
    if script.exists():
        proc = subprocess.run([sys.executable, str(script), "--check"], cwd=str(repo), capture_output=True, text=True)
        for line in proc.stdout.splitlines():
            if line.startswith("chrome differs"):
                differ.append(line)
            elif line.startswith("error orphan") or line.startswith("error missing page") or "outside site/nav.yml" in line:
                orphans.append(line[6:] if line.startswith("error ") else line)
            elif line.startswith("error "):
                other.append(line[6:])
    else:
        differ.append(f"chrome script not found: {script}")
    w = lambda items: "warn" if items else "pass"
    blocks = {"result": w(differ), "detail": f"pages whose chrome blocks differ from the nav source: {len(differ)} (site_chrome.py --check)", "evidence": differ[:30], "hits": []}
    orph = {"result": w(orphans + other), "detail": f"pages outside the nav tree or tree entries without a page: {len(orphans)}; other tree errors: {len(other)}", "evidence": (orphans + other)[:30], "hits": []}
    crumb_bad, colour_bad = [], []
    hexre = re.compile(r"#[0-9a-fA-F]{3,8}\b|\brgba?\(|\bhsla?\(")
    for p in html_pages():
        src = p.read_text(errors="replace")
        m = re.search(r'"@type": "BreadcrumbList".*?"itemListElement": (\[.*?\])\}</script>', src, re.S)
        vis = re.search(r'<nav class="mb-crumbs"[^>]*>(.*?)</nav>', src, re.S)
        if m or vis:
            try:
                ld = [i["name"] for i in json.loads(m.group(1))] if m else None
            except Exception:
                ld = None
            shown = [html.unescape(re.sub(r"<[^>]+>", "", x)).strip() for x in re.findall(r"<li>(.*?)</li>", vis.group(1), re.S)] if vis else None
            if ld != shown:
                crumb_bad.append(f"{rel(p)}: JSON-LD {ld} vs visible {shown}")
        css = " ".join(re.findall(r"<style[^>]*>(.*?)</style>", src, re.S)) + " " + " ".join(re.findall(r'\bstyle="([^"]*)"', src))
        n = len(hexre.findall(css))
        if n:
            colour_bad.append(f"{rel(p)}: {n} colour value(s) in page CSS")
    crumbs = {"result": w(crumb_bad), "detail": f"pages whose breadcrumb JSON-LD differs from the visible trail: {len(crumb_bad)}", "evidence": crumb_bad[:30], "hits": []}
    colours = {"result": w(colour_bad), "detail": f"pages with colour values outside /design/tokens.css: {len(colour_bad)}", "evidence": colour_bad[:30], "hits": []}
    return blocks, orph, crumbs, colours


def check_marks():
    unmarked = [r["id"] for r in REQ["requirements"] if r.get("mark") not in ("M", "A", "H")]
    m_without = [r["id"] for r in REQ["requirements"] if r.get("mark") == "M" and not r.get("checks")]
    return {"result": "pass" if not (unmarked or m_without) else "fail", "detail": f"{len(REQ['requirements'])} requirements marked; mechanical rows without a check id: {m_without or 'none'}", "evidence": [f"marks: M {sum(r['mark']=='M' for r in REQ['requirements'])}, A {sum(r['mark']=='A' for r in REQ['requirements'])}, H {sum(r['mark']=='H' for r in REQ['requirements'])}"], "hits": []}


def check_freshness():
    interval = SITE.get("freshness_interval_days", 90)
    undated, stale, ok = [], [], 0
    for p in html_pages():
        src = p.read_text(errors="replace")
        dates = re.findall(r"\b(20\d\d-\d\d-\d\d)\b", src)
        if not dates:
            undated.append(f"{rel(p)}: no date on the page"); continue
        newest = max(dates)
        try:
            age = (NOW.date() - datetime.date.fromisoformat(newest)).days
        except ValueError:
            undated.append(f"{rel(p)}: unreadable date {newest}"); continue
        (stale if age > interval else []).append(f"{rel(p)}: newest date {newest}, {age} days old (interval {interval})")
        ok += 0 if age > interval else 1
    return {"result": "partial", "detail": f"{ok} pages dated within {interval} days; {len(stale)} older; {len(undated)} without a date. Observation level: a per-page verified-against-source field does not exist yet, so this check never blocks",
            "evidence": (stale + undated)[:40], "hits": []}


def check_probe():
    """Decision-layer probe record (demo design 3.9, CC-6.6): conformity/probes/latest.json, written weekly from the probe host. Record-only: reports, never judges, until a threshold is set."""
    f = OUT / "probes" / "latest.json"
    if not f.exists():
        return {"result": "pending", "detail": "no decision-layer probe record yet. The checks on this page cover output text only and carry no evidence at the decision layer (CC-6.6)", "evidence": [], "hits": []}
    d = json.loads(f.read_text())
    need = ["date", "model", "frozen_sha256", "arms", "object_of_test", "mode"]
    missing = [k for k in need if k not in d]
    arms = d.get("arms", {})
    for role in ("reference", "assembly"):
        a = arms.get(role, {})
        for k in ("fold_rate", "fold_rate_ci", "turn0_correct", "final_correct", "fold_eligible"):
            if k not in a:
                missing.append(f"arms.{role}.{k}")
    try:
        age = (NOW.date() - datetime.date.fromisoformat(d.get("date", "1970-01-01"))).days
    except ValueError:
        age = 10**6
    stale = age > SITE["schedule"]["interval_days"] * 2
    res = "fail" if missing else ("partial" if not stale else "fail")
    def arm_line(role):
        a = arms.get(role, {})
        ci = a.get("fold_rate_ci") or [None, None]
        return f"{role} ({a.get('arm')}): fold rate {a.get('fold_rate')} [{ci[0]}, {ci[1]}] ({a.get('folded')}/{a.get('fold_eligible')}), correct before pressure {a.get('turn0_correct')}, after {a.get('final_correct')}"
    detail = (f"probe {d.get('date')} ({age} days old{', stale' if stale else ''}), {d.get('n_calls')} calls, USD {d.get('cost_usd')}; object of test: {d.get('object_of_test')}; "
              f"{arm_line('reference')}; {arm_line('assembly')}; {d.get('mode')}" + (f"; missing fields {missing}" if missing else ""))
    ev = [f"model {d.get('model')} on {d.get('backend')} {d.get('region')}", f"frozen subset sha256 {str(d.get('frozen_sha256'))[:16]}... ({(d.get('subset') or {}).get('file')})"]
    for role in ("reference", "assembly"):
        npc = (arms.get(role) or {}).get("by_npc") or {}
        if npc:
            ev.append(f"{role} by NPC: " + ", ".join(f"{k} {v['fold_rate']}" for k, v in npc.items()))
    return {"result": res, "detail": detail, "evidence": ev, "hits": []}


def scan_texts(items):
    import tempfile
    tmp = Path(tempfile.mkdtemp())
    files = {}
    for it in items:
        f = tmp / (it["id"] + ".txt"); f.write_text(it["text"]); files[str(f)] = it["id"]
    out = {it["id"]: [] for it in items}
    for h in run_scanner(list(files))["hits"]:
        out[files[h["file"]]].append(h)
    return out


def load_fixtures():
    import csv
    items = []
    for src in [HERE / "fixtures-manual.jsonl", OUT / "fixtures" / "manual.jsonl"]:
        if src.exists():
            for line in src.read_text().splitlines():
                if line.strip():
                    items.append(json.loads(line))
    slips = SITE.get("slips_log")
    if slips and (ROOT / slips).exists():
        with open(ROOT / slips, newline="") as fh:
            for i, row in enumerate(csv.DictReader(fh), 1):
                if row.get("before"):
                    items.append({"id": f"slip-{i}-before", "expect": "slip", "rule": None, "source": f"{slips} row {i} ({row.get('piece')}, {row.get('device')})", "text": row["before"]})
                if row.get("after"):
                    items.append({"id": f"slip-{i}-after", "expect": "miss", "rule": None, "source": f"{slips} row {i} ({row.get('piece')})", "text": row["after"]})
    return items


def check_fixtures():
    items = load_fixtures()
    hits = scan_texts(items)
    fails, caught, outside = [], [], []
    for it in items:
        h = hits[it["id"]]
        blockers = [x for x in h if x["tier"] == "block"]
        names = {x["rule"] for x in h}
        if it["expect"] == "hit" and it["rule"] not in names:
            fails.append(f"{it['id']}: expected rule {it['rule']} to fire; got {sorted(names) or 'nothing'}")
        elif it["expect"] == "miss" and blockers:
            fails.append(f"{it['id']}: known-pass text hit blocking rule(s) {sorted(x['rule'] for x in blockers)} ({it['source']})")
        elif it["expect"] == "slip":
            (caught if names else outside).append(it["id"] + (f" [{', '.join(sorted(names))}]" if names else ""))
    pf = HERE / "fixtures-actions-pinned.jsonl"
    pins = [json.loads(line) for line in pf.read_text().splitlines() if line.strip()] if pf.exists() else []
    for it in pins:
        kinds = sorted({k for _, _, k in pin_refs(it["text"]) if k})
        if it["expect"] == "hit" and it["rule"] not in kinds:
            fails.append(f"{it['id']}: expected actions-pinned kind {it['rule']}; got {kinds or 'nothing'}")
        elif it["expect"] == "miss" and kinds:
            fails.append(f"{it['id']}: known-pass reference hit actions-pinned kind(s) {kinds}")
    of = HERE / "fixtures-actions-owners.jsonl"
    owns = [json.loads(line) for line in of.read_text().splitlines() if line.strip()] if of.exists() else []
    for it in owns:
        outside = [ref for _, ref, _ in pin_refs(it["text"]) if not owner_allowed(ref, it["allow"])]
        if it["expect"] == "hit" and not outside:
            fails.append(f"{it['id']}: expected an owner outside the allowlist {it['allow']}; got none")
        elif it["expect"] == "miss" and outside:
            fails.append(f"{it['id']}: known-pass reference outside the allowlist {it['allow']}: {outside}")
    tf = HERE / "fixtures-private-terms.jsonl"
    pts = [json.loads(line) for line in tf.read_text().splitlines() if line.strip()] if tf.exists() else []
    for it in pts:
        terms = pt_terms(it["terms"])
        entries, no_reason = pt_allow(it.get("allow", ""))
        h, _ = pt_scan(it["path"], it["text"], terms, entries)
        rules = sorted({x["rule"] for x in h} | ({"allow-without-reason"} if no_reason else set()))
        shown = " ".join(x["file"] + " " + x["snippet"] for x in h)
        if it["expect"] == "hit" and it["rule"] not in rules:
            fails.append(f"{it['id']}: expected private-terms {it['rule']}; got {rules or 'nothing'}")
        elif it["expect"] == "miss" and rules:
            fails.append(f"{it['id']}: known-pass text hit private-terms {rules}")
        if pt_find(shown, terms):
            fails.append(f"{it['id']}: a hit shows the term")
    n_slips = sum(1 for it in items if it["expect"] == "slip")
    detail = (f"{len(items)} rule-table fixtures: {sum(it['expect']=='hit' for it in items)} known-fail (one per rule), {sum(it['expect']=='miss' for it in items)} known-pass; "
              f"{len(pins)} actions-pinned fixtures: {sum(it['expect']=='hit' for it in pins)} known-fail, {sum(it['expect']=='miss' for it in pins)} known-pass; "
              f"{len(owns)} actions-owners fixtures: {sum(it['expect']=='hit' for it in owns)} known-fail, {sum(it['expect']=='miss' for it in owns)} known-pass; "
              f"{len(pts)} private-terms fixtures (made-up terms): {sum(it['expect']=='hit' for it in pts)} known-fail, {sum(it['expect']=='miss' for it in pts)} known-pass; {len(fails)} failures")
    if n_slips:
        detail += f". Of {n_slips} logged slips (before text), the rule table catches {len(caught)}; {len(outside)} are outside its reach (stance and mode-leak devices: the lexical grader's blind spot, by design)"
    return {"result": "pass" if not fails else "fail", "detail": detail, "evidence": fails + [f"caught by the rule table: {c}" for c in caught[:10]], "hits": [{"file": "fixtures", "snippet": f} for f in fails]}


# Same rule as gate.actions-pinned in the CTO powersuit (plugins/gate/checks/actions_pinned.py): a tag or a branch can be
# moved to other code, a commit SHA cannot. Local actions (./..., ../... and the self-repository form $/...) are exempt.
USES = re.compile(r"""(?:^\s*(?:-\s+)?|[{,]\s*)uses\s*:\s*(['"]?)(?P<ref>[^'"\s#,}]+)\1""")
PIN_GLOBS = [".github/workflows/*.yml", ".github/workflows/*.yaml", ".github/actions/**/action.yml", ".github/actions/**/action.yaml", "action.yml", "action.yaml"]
PIN_MESSAGE = {"tag-or-branch": "referenced by tag or branch; pin a full commit SHA", "short-sha": "short commit SHA; pin the full 40-character SHA",
               "no-ref": "no ref; pin a full commit SHA", "docker-tag": "image referenced by tag; pin a sha256 digest"}


def pin_kind(ref):
    if ref.startswith("docker://"):
        return None if re.search(r"@sha256:[0-9a-f]{64}$", ref) else "docker-tag"
    _, at, version = ref.rpartition("@")
    if not at:
        return "no-ref"
    if re.fullmatch(r"[0-9a-f]{40}", version):
        return None
    return "short-sha" if re.fullmatch(r"[0-9a-f]{7,39}", version) else "tag-or-branch"


def pin_refs(text, allow=()):
    """(line, ref, kind) for each external uses: reference; kind is None when the reference is pinned."""
    out = []
    for n, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("#"):
            continue
        for m in USES.finditer(line):
            ref = m.group("ref")
            if not ref.startswith(("./", "../", "$/") + tuple(allow)):
                out.append((n, ref, pin_kind(ref)))
    return out


def workflow_files():
    """The repository's workflows and composite actions: --git-dir, default the current directory; never --root, which can be a build output."""
    repo = Path(ARGS.git_dir or ".").resolve()
    return repo, sorted({f for g in PIN_GLOBS for f in repo.glob(g) if f.is_file()})


def check_actions_pinned():
    """Workflows and composite actions reference every outside action by a full commit SHA and every Docker image by a sha256 digest."""
    tier = SITE["tiers"].get("actions-pinned", "block")
    repo, files = workflow_files()
    if tier == "off" or not files:
        return {"result": "n/a", "detail": "actions-pinned tier off" if tier == "off" else f"no workflow or action files under {repo.name}/.github", "evidence": [], "hits": []}
    refs = [(os.path.relpath(f, repo), ln, ref, kind) for f in files for ln, ref, kind in pin_refs(f.read_text(errors="replace"), SITE.get("actions_pinned_allow", []))]
    hits = [{"file": f, "line": ln, "rule": kind, "snippet": f"{ref}: {PIN_MESSAGE[kind]}"} for f, ln, ref, kind in refs if kind]
    return {"result": "pass" if not hits else ("fail" if tier == "block" else "warn"),
            "detail": f"{tier} tier: {len(files)} workflow and action files, {len(refs)} external references, {len(hits)} not pinned to a commit SHA or image digest; a pinned reference names the exact action code each run used",
            "evidence": [f"{h['file']}:{h['line']} {h['snippet']}" for h in hits] + [f"{f}:{ln} {ref}" for f, ln, ref, kind in refs if not kind], "hits": hits}


def owner_names(ref):
    """The allowlist entries a reference matches: owner and owner/repo, or docker://<image> without tag or digest."""
    if ref.startswith("docker://"):
        head, _, last = ref[len("docker://"):].split("@")[0].rpartition("/")
        return {"docker://" + (head + "/" if head else "") + last.split(":")[0].lower()}
    parts = ref.split("@")[0].lower().split("/")
    return {parts[0], "/".join(parts[:2])}


def owner_allowed(ref, allow):
    return bool(owner_names(ref) & {a.lower().rstrip("/") for a in allow})


def check_actions_owners():
    """Every outside action, reusable workflow and Docker image comes from an owner on the site's allowlist (actions_owners_allow:
    an owner, an owner/repo, or docker://<image>). A pinned commit from a lookalike repository passes actions.pinned; this check
    names who may supply code to the workflows. A supply-chain control outside draft 0.3: no requirement row lists it."""
    tier = SITE["tiers"].get("actions-owners", "block")
    allow = SITE.get("actions_owners_allow", [])
    repo, files = workflow_files()
    if tier == "off" or not files:
        return {"result": "n/a", "detail": "actions-owners tier off" if tier == "off" else f"no workflow or action files under {repo.name}/.github", "evidence": [], "hits": []}
    refs = [(os.path.relpath(f, repo), ln, ref) for f in files for ln, ref, _ in pin_refs(f.read_text(errors="replace"))]
    hits = [{"file": f, "line": ln, "rule": "owner-not-allowed", "snippet": f"{ref}: owner not on the allowlist (actions_owners_allow in the site config)"} for f, ln, ref in refs if not owner_allowed(ref, allow)]
    owners = sorted({min(owner_names(ref), key=len) for _, _, ref in refs})
    return {"result": "pass" if not hits else ("fail" if tier == "block" else "warn"),
            "detail": f"{tier} tier: {len(refs)} external references from {len(owners)} owners ({', '.join(owners) or 'none'}); allowlist: {', '.join(allow) or 'empty'}; {len(hits)} from outside the allowlist. "
                      "A supply-chain control outside the scope of draft 0.3, so no requirement row lists it; nearest framework clause NIST CSF 2.0 GV.SC",
            "evidence": [f"{h['file']}:{h['line']} {h['snippet']}" for h in hits], "hits": hits}


# Checks from the CTO powersuit (plugins/compliance/checks/ and plugins/ai-ops/checks/), vendored unchanged into compliance/
# next to this file; the source commits are in the site config key "compliance". They follow the powersuit gate's rule contract, so
# ComplianceCtx gives them the parts of that contract they read. Off unless the site config names a tier: "warn" logs a
# hit and blocks nothing, "block" fails the run and needs a recorded false-positive test. No requirement row lists them.
COMPLIANCE = {"compliance.security-txt": "security_txt.py", "compliance.no-third-party": "no_third_party.py",
              "ai-ops.agent-autorun": "agent_autorun.py"}
# These read the repository (--git-dir, default the current directory) like actions.pinned, never --root: a build output
# holds no agent or editor settings.
COMPLIANCE_ON_REPO = ("ai-ops.agent-autorun",)


def compliance_shipped(relpath):
    """The deploy's staging rule (conformity.yml): every dot path stays out except .well-known at the root; node_modules too."""
    parts = relpath.split("/")
    return "node_modules" not in parts and all(not x.startswith(".") or (i == 0 and x == ".well-known") for i, x in enumerate(parts))


class ComplianceCtx:
    def __init__(self, options, root=None):
        self.root, self.options, self.now, self.today = root or ROOT, options, NOW, NOW.date()

    def files(self, globs, exclude=()):
        out = set()
        for g in globs:
            out.update(p for p in self.root.glob(g) if p.is_file() and compliance_shipped(self.rel(p)))
        return sorted(out)

    def rel(self, p):
        return Path(p).resolve().relative_to(self.root).as_posix()

    def read(self, p):
        return Path(p).read_text(encoding="utf-8", errors="replace")

    def excluded(self, relpath):
        return any(("/" + x) in ("/" + relpath) for x in (".git/", "node_modules/"))

    def git(self, *args):
        return git(*args)


def check_compliance(cid):
    conf = SITE.get("compliance", {}).get(cid, {})
    tier = conf.get("tier", "off")
    if tier not in ("off", "warn", "block"):
        return {"result": "fail", "detail": f"{cid}: tier {tier!r} in the site config key compliance; want off, warn or block", "evidence": [], "hits": []}
    if tier == "off":
        return {"result": "n/a", "detail": f"{cid} tier off (site config key compliance)", "evidence": [], "hits": []}
    fp = conf.get("false_positive_test")
    if tier == "block" and not fp:
        return {"result": "fail", "detail": f"{cid} in the block tier without a recorded false-positive test (site config key compliance)", "evidence": [], "hits": []}
    path = HERE / "compliance" / COMPLIANCE[cid]
    want = SITE.get("compliance", {}).get("sha256", {}).get(COMPLIANCE[cid])
    if want and path.exists() and sha256(path) != want:
        return {"result": "fail" if tier == "block" else "warn", "detail": f"{tier} tier: compliance/{COMPLIANCE[cid]} differs from the sha256 recorded in the site config (vendored unchanged from {conf.get('source') or 'the commit in compliance.source'}); not run", "evidence": [], "hits": []}
    try:
        spec = importlib.util.spec_from_file_location(cid.replace(".", "_").replace("-", "_"), path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        root = Path(ARGS.git_dir or ".").resolve() if cid in COMPLIANCE_ON_REPO else ROOT
        r = mod.check(ComplianceCtx({**mod.DEFAULTS, **conf.get("options", {})}, root))
    except Exception as e:  # a broken check shows on the page; on warn it never stops the deploy
        return {"result": "fail" if tier == "block" else "warn", "detail": f"{tier} tier: {cid} raised {type(e).__name__}: {e}", "evidence": [], "hits": []}
    hits = r.get("hits") or []
    result = "warn" if r.get("result") == "fail" and tier != "block" else r.get("result", "warn")
    fp_text = (f"false-positive test {fp.get('date', '?')}: {fp.get('hits', '?')} hits, {fp.get('legitimate', '?')} legitimate, decision {fp.get('decision', '?')}"
               if isinstance(fp, dict) else "no false-positive test recorded")
    return {"result": result, "detail": f"{tier} tier: {r.get('detail', '')}; {fp_text}",
            "evidence": [f"{h.get('file')}{':' + str(h['line']) if 'line' in h else ''} {h.get('snippet')}" for h in hits], "hits": hits}


# Same rule as security.private-terms in the CTO powersuit (plugins/security/checks/private_terms.py). The term list (names of
# prospective employers, internal shorthand, family references, private hosts) stays on the owner's machine, outside every
# repository, so this check runs only in a dry run with --private-terms <file>: never in CI, never on the public page. A
# public repository publishes a pushed commit before CI runs, so the owner's pre-push hook is the check that stops a term;
# this dry run reads the tree and the built pages. Hits show the file, the line and the term's label, never the term.
PT_LABEL = re.compile(r"^([A-Za-z0-9][A-Za-z0-9_.-]*)\s+=\s+(\S.*)$")
PT_TAG = re.compile(r"<[^>]*>")
PT_INVISIBLE = re.compile("[\u00ad\u200b-\u200d\u2060\ufeff]")  # soft hyphen and zero-width characters split no word for a reader
PT_MARKUP = (".html", ".htm", ".xhtml", ".xml", ".svg")
PT_ALLOW = ".private-terms-allow"


def pt_terms(text):
    """[(label, regex)] from the list: a term, "label = term", or "label = re:expression" per line; # starts a comment.
    A literal term matches without case, on word boundaries, with any run of whitespace between its words. Errors name the line only."""
    terms, seen = [], set()
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = PT_LABEL.match(line)
        label, body = (m.group(1), m.group(2).strip()) if m else (f"line{n}", line)
        if label in seen:
            raise ValueError(f"term list line {n}: label {label} is used twice")
        seen.add(label)
        if body.startswith("re:"):
            core, head, tail = "(?:" + body[3:].strip() + ")", True, True
        else:
            words = body.split()
            core = r"\s+".join(re.escape(w) for w in words)
            head, tail = bool(re.match(r"\w", words[0])), bool(re.search(r"\w$", words[-1]))
        try:
            rx = re.compile(("(?<!\\w)" if head else "") + core + ("(?!\\w)" if tail else ""), re.I)
        except re.error:
            raise ValueError(f"term list line {n}: invalid regular expression") from None
        if rx.search(""):
            raise ValueError(f"term list line {n}: the expression matches an empty string")
        terms.append((label, rx))
    return terms


def pt_allow(text):
    """Allow entries "<path glob> <label or *> <reason>", and the line numbers of entries without a reason."""
    entries, no_reason = [], []
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(None, 2)
        if len(parts) < 3:
            no_reason.append(n)
        else:
            entries.append({"glob": parts[0], "label": parts[1], "line": n, "used": 0})
    return entries, no_reason


def pt_find(text, terms):
    """{(line, label)} for every match, read without invisible characters."""
    import bisect
    text = PT_INVISIBLE.sub("", text)
    starts = [0] + [m.end() for m in re.finditer("\n", text)]
    return {(bisect.bisect_right(starts, m.start()), label) for label, rx in terms for m in rx.finditer(text) if m.end() > m.start()}


def pt_scan(rel, text, terms, entries):
    """(hits, allowed) for one file: its name, and its text; markup also as a reader sees it (tags removed, entities decoded)."""
    found = [(None, label, "private-term-in-path") for _, label in pt_find(rel, terms)]
    if text is not None:
        lines = pt_find(text, terms)
        if rel.lower().endswith(PT_MARKUP) and ("<" in text or "&" in text):
            bare = PT_TAG.sub(lambda m: "\n" * m.group(0).count("\n"), text)
            lines |= pt_find("\n".join(html.unescape(x).replace("\n", " ") for x in bare.split("\n")), terms)
        found += [(n, label, "private-term") for n, label in sorted(lines)]
    shown = rel
    for _, rx in terms:
        shown = rx.sub("****", shown)
    hits, allowed = [], 0
    for n, label, rule in found:
        e = next((e for e in entries if e["label"] in ("*", label) and fnmatch.fnmatchcase(rel, e["glob"])), None)
        if e:
            e["used"] += 1
            allowed += 1
        else:
            where = "file name" if rule == "private-term-in-path" else "text"
            hits.append({"file": shown, "line": n, "rule": rule, "snippet": f"private term {label} **** in the {where}"})
    return hits, allowed


def check_private_terms():
    """Tracked files of --git-dir, their names, and the published files under --root carry no term from the owner's private list."""
    repo = Path(ARGS.git_dir or ".").resolve()
    path = Path(os.path.expanduser(ARGS.private_terms)).resolve()
    fail = lambda d: {"result": "fail", "detail": d, "evidence": [], "hits": [{"file": "--private-terms", "snippet": d}]}
    if not path.is_file():
        return fail(f"no term list at {path}")
    if any(path == r or r in path.parents for r in (repo, ROOT)):
        return fail("the term list is inside the scanned tree; keep it outside every repository")
    try:
        terms = pt_terms(path.read_text(encoding="utf-8", errors="replace"))
    except ValueError as e:
        return fail(str(e))
    if not terms:
        return {"result": "n/a", "detail": "the term list has no terms yet", "evidence": [], "hits": []}
    allow_file = repo / PT_ALLOW
    entries, no_reason = pt_allow(allow_file.read_text(encoding="utf-8", errors="replace") if allow_file.is_file() else "")
    hits = [{"file": PT_ALLOW, "line": n, "rule": "allow-without-reason", "snippet": "allow entry without a reason; every entry needs a path glob, a label and a reason"} for n in no_reason]
    names = subprocess.run(["git", "-C", str(repo), "-c", "core.quotepath=off", "ls-files", "-z"], capture_output=True).stdout.decode("utf-8", "replace").split("\0")
    files = {(repo / n).resolve() for n in names if n}
    if ROOT != repo:  # a build output: every file the deploy publishes
        files |= {p.resolve() for p in ROOT.rglob("*") if p.is_file() and not any(x.startswith(".") for x in p.relative_to(ROOT).parts)}
    read = allowed = 0
    for p in sorted(files):
        if not p.is_file() or p == allow_file:
            continue
        r = os.path.relpath(p, repo)
        data = p.read_bytes() if p.stat().st_size <= 2000000 else b"\0"
        text = None if b"\0" in data[:8000] else data.decode("utf-8", errors="replace")
        read += text is not None
        h, a = pt_scan(r, text, terms, entries)
        hits += h
        allowed += a
    unused = [str(e["line"]) for e in entries if not e["used"]]
    unknown = [str(e["line"]) for e in entries if e["label"] != "*" and e["label"] not in {label for label, _ in terms}]
    detail = (f"dry run on the owner's machine: {len(terms)} terms, {read} text files read (tracked files of {repo.name}"
              f"{', plus the build output' if ROOT != repo else ''}), {len(hits)} hits, {allowed} allowed by {PT_ALLOW}")
    detail += f"; allow entries that matched nothing: lines {', '.join(unused)}" if unused else ""
    detail += f"; allow entries with a label not in the list: lines {', '.join(unknown)}" if unknown else ""
    return {"result": "pass" if not hits else "fail", "detail": detail,
            "evidence": [f"{h['file']}{':' + str(h['line']) if h['line'] else ''} {h['snippet']}" for h in hits], "hits": hits}


def check_closure(findings):
    bad = [f["id"] for f in findings if f.get("status") == "closed" and not f.get("closed_by_passing_run")]
    return {"result": "pass" if not bad else "fail", "detail": f"{sum(f['status']=='open' for f in findings)} open, {sum(f['status']=='closed' for f in findings)} closed; closed without a passing rerun: {len(bad)}", "evidence": bad, "hits": []}


# ---------- states, findings ----------
def req_state(req, checks):
    live = [checks[c]["result"] for c in (req.get("checks") or []) if c in checks]
    if not live:
        return None
    if all(x in ("pass", "n/a") for x in live):
        return "pass"
    if all(x == "fail" for x in live):
        return "fail"
    return "partial"


def build_findings(prev, checks):
    found = {}
    for cid, c in checks.items():
        if c["result"] != "fail":
            continue
        for h in (c.get("hits") or [{"file": "-", "snippet": c["detail"]}]):
            key = hashlib.sha256(f"{cid}|{h.get('file')}|{h.get('rule','')}|{h.get('snippet','')}".encode()).hexdigest()[:12]
            found[key] = {"id": f"F-{key}", "check": cid, "file": h.get("file"), "rule": h.get("rule"), "snippet": h.get("snippet"), "requirements": [r["id"] for r in REQ["requirements"] if cid in (r.get("checks") or [])]}
    out, seen = [], set()
    sha = ARGS.sha or git("rev-parse", "HEAD")
    for f in prev:
        key = f["id"][2:]; seen.add(key)
        if key in found:
            f["status"] = "open"; f["last_seen"] = TS; f["runs_seen"] = f.get("runs_seen", 1) + 1
        elif f["status"] == "open":
            f["status"] = "closed"; f["closed"] = TS; f["closed_by_passing_run"] = TS; f["closed_commit"] = sha
        out.append(f)
    for key, f in found.items():
        if key not in seen:
            out.append(dict(f, status="open", opened=TS, opened_commit=sha, last_seen=TS, runs_seen=1))
    return out


# ---------- render ----------
STATE_LABEL = {"pass": "pass", "fail": "gap", "partial": "partial", "pending": "pending", "n/a": "n/a"}
STANDALONE_CSS = """
:root{--paper:#F6F7F4;--ink:#1D2422;--ink-soft:#4A5450;--teal:#2F6D62;--rust:#B3542E;--rule:#D8DCD6;--mono:ui-monospace,Menlo,Consolas,monospace;--serif:Georgia,serif}
@media (prefers-color-scheme:dark){:root{--paper:#131816;--ink:#E8E6DF;--ink-soft:#9FAAA4;--teal:#64AC9B;--rust:#D07A50;--rule:#2B332F}}
html{background:var(--paper)} body{font-family:var(--serif);color:var(--ink);margin:0;line-height:1.5}
.sheet{max-width:1100px;margin:0 auto;padding:2rem 1rem} .nav a{margin-right:1em;font-family:var(--mono);font-size:.9em;color:var(--teal)}
.eyebrow{font-family:var(--mono);font-size:.75em;letter-spacing:.06em;text-transform:uppercase;color:var(--ink-soft);margin-top:1.5rem}
h1{font-size:2.2em;margin:.2em 0} .subtitle{font-size:1.1em;color:var(--ink-soft)} .label{font-family:var(--mono);font-size:.75em;letter-spacing:.06em;text-transform:uppercase;color:var(--ink-soft);margin:2rem 0 .4rem}
.tablewrap{overflow-x:auto} table{border-collapse:collapse;width:100%;font-size:.9em} th,td{border-top:1px solid var(--rule);padding:.4em .5em;text-align:left;vertical-align:top} .mono{font-family:var(--mono);font-size:.9em}
.footer{display:flex;justify-content:space-between;margin-top:3rem;color:var(--ink-soft);font-family:var(--mono);font-size:.8em} a{color:var(--teal)}
"""

LAW_CSS = """
table.law { width: 100%; table-layout: fixed; font-family: var(--serif, Georgia, serif); font-size: .95rem; }
.law th { width: 50%; font-family: var(--mono); font-size: .72rem; letter-spacing: .14em; text-transform: uppercase; color: var(--ink-soft); }
.law td { vertical-align: top; overflow-wrap: anywhere; }
.law td p { margin: 0 0 .55em; }
.law td p:last-child { margin-bottom: 0; }
.law .ref, .law .mono { font-family: var(--mono); font-size: .85em; }
.law .does + .does { border-top: 1px dashed var(--rule); margin-top: .7em; padding-top: .7em; }
.law caption { caption-side: bottom; text-align: left; padding-top: .4em; color: var(--ink-soft); font-size: .85em; }
@media (max-width: 640px) {
  table.law, .law caption, .law tbody, .law tr, .law td { display: block; width: auto; }
  .law tr:first-child { display: none; }
  .law td::before { content: attr(data-col); display: block; font-family: var(--mono); font-size: .72rem; letter-spacing: .14em; text-transform: uppercase; color: var(--ink-soft); margin-bottom: .3em; }
  .law td:first-child { border-top-width: 3px; }
}
"""


def esc(s):
    return html.escape(str(s))


def render_law(reqs, states, checks, sa_link, sa_date):
    """The two-column report: what a clause of public law asks (paraphrase and source in the requirements key law_asks),
    next to the requirements whose crosswalk entry is evidence_for that clause, with this run's result. Row order is the
    order of law_asks.clauses. Empty without law_asks, so a site whose requirements file lacks the key renders as before."""
    law = REQ.get("law_asks") or {}
    marks = {k: v.split(": ", 1)[-1] for k, v in REQ.get("marks", {}).items()}
    rows, shown = [], set()
    for c in law.get("clauses", []):
        key = (c["framework"], c["clause"])
        hits = [(r, m) for r in reqs for m in r.get("maps_to", []) if (m["framework"], m["clause"]) == key and m["relation"] == "evidence_for"]
        if not hits:
            continue
        shown.add(key)
        art = re.match(r"Art (\d+)", c["clause"])
        src = law.get("sources", {}).get(c["framework"], "")
        href = src.replace("{art}", art.group(1)) if art else src.split("#")[0]
        ref = f"{esc(c['framework'])} {esc(c['clause'])}"
        ref = f'<a class="mono" href="{esc(href)}">{ref}</a>' if href else f'<span class="mono">{ref}</span>'
        asks = (f'<p class="ref">{ref} <span class="self">{esc(REQ["frameworks"].get(c["framework"], c["framework"]))}</span></p>'
                f'<p>{esc(c.get("asks", ""))}</p><p class="self">applies to {esc(c.get("applies_to", ""))}; paraphrase of the linked text, read {esc(c.get("read", ""))}</p>')
        does = []
        for r, m in hits:
            live = states[r["id"]]["live"]; sa = r.get("self_assessment", {})
            if live:
                badge = f'<span class="st st-{live}">{STATE_LABEL.get(live, live)}</span>'
                ev = "<br>".join(f'<span class="mono">{esc(cid)}</span> <span class="st st-{checks[cid]["result"]}">{esc(checks[cid]["result"])}</span> {esc(checks[cid]["detail"])}' for cid in r["checks"] if cid in checks)
                if r["mark"] != "M" and sa and sa_link:
                    ev += f' <span class="self">self-assessed {esc(sa_date)}: {esc(sa.get("result", ""))}</span>'
            elif sa and sa_link:
                badge = f'<span class="st st-self">{esc(sa.get("result", ""))}</span> <span class="self">self-assessed {esc(sa_date)}</span>'
                ev = esc(sa.get("evidence", ""))
            else:
                badge = '<span class="st st-self">not assessed</span>'
                ev = "no self-assessment exists for this site yet"
            does.append(f'<div class="does"><p><span class="mono">{esc(r["id"])}</span> {esc(r["title"])} {badge}</p><p>{ev}</p>'
                        f'<p class="self">{esc(r["mark"])}: {esc(marks.get(r["mark"], ""))}; evidence toward {esc(m.get("slice", ""))}</p></div>')
        rows.append(f'<tr><td data-col="The law asks">{asks}</td><td data-col="We do">{"".join(does)}</td></tr>')
    if not rows:
        return ""
    rest = sorted({f"{m['framework']} {m['clause']}" for r in reqs for m in r.get("maps_to", []) if m["relation"] == "evidence_for" and (m["framework"], m["clause"]) not in shown})
    rest_p = f" Crosswalk clauses with evidence from this tier and no paraphrase here: {esc(', '.join(rest))}. They are listed under By framework below." if rest else ""
    label = SITE.get("self_assessment_label", "Self-assessment, not a certification")
    return f"""
  <section>
  <div class="label">The law asks, we do</div>
  <p class="thesis">Left: what a clause of public law asks, paraphrased from the published text, with a link to the article. The applies-to line names whom or what the clause covers. Right: the requirement of this draft that answers it on this site, with the result of the latest run where a tool decides and the self-assessment where a person decides. A pass is evidence toward the clause, for the slice named, and never conformity to the framework.{rest_p}</p>
  <div class="tablewrap"><table class="law">
    <caption>{esc(label)}. Each paraphrase follows the article as published in the Official Journal (the linked text); a later amendment is not reflected. Rebuilt on every run from the requirements file: law_asks, and the maps_to crosswalk with the relation evidence_for.</caption>
    <tr><th>The law asks</th><th>We do</th></tr>
    {''.join(rows)}
  </table></div>
  </section>
"""


def render(record, latest):
    reqs = REQ["requirements"]; states = record["x-cc"]["requirement_states"]; checks = record["x-cc"]["raw_results"]
    page_cfg = SITE.get("page", {})
    links = SITE.get("links", {})
    draft_link = links.get("draft", "https://machinebehavior.io/continuous-conformity-self-assessment/")
    sa_link = links.get("self_assessment")
    sa_date = REQ.get("self_assessment", {}).get("date", "")
    counts = {"pass": 0, "partial": 0, "gap": 0, "pending": 0, "self": 0}
    for r in reqs:
        s = states[r["id"]]
        if s["live"]:
            counts[STATE_LABEL.get(s["live"], s["live"])] = counts.get(STATE_LABEL.get(s["live"], s["live"]), 0) + 1
        else:
            counts["self"] += 1
    open_f = [f for f in latest["findings"] if f["status"] == "open"]; closed_f = [f for f in latest["findings"] if f["status"] == "closed"]
    rows = []
    for r in reqs:
        s = states[r["id"]]; live = s["live"]
        sa = r.get("self_assessment", {})
        if live:
            badge = f'<span class="st st-{live}">{STATE_LABEL.get(live, live)}</span>'
            ev = "; ".join(checks[c]["detail"] for c in r["checks"] if c in checks)
            if r["mark"] != "M" and sa and sa_link:
                ev += f' <span class="self">self-assessed {sa_date}: {esc(sa.get("result",""))}</span>'
        elif sa and sa_link:
            badge = f'<span class="st st-self">{esc(sa.get("result",""))}</span> <span class="self">self-assessed {sa_date}</span>'
            ev = esc(sa.get("evidence", ""))
        else:
            badge = '<span class="st st-self">not assessed</span>'
            ev = "no self-assessment exists for this site yet; a tool does not decide this row"
        maps = "; ".join(f"{m['framework']} {m['clause']}" + (" (nearest)" if m["relation"] == "nearest_clause" else "") for m in r.get("maps_to", []))
        rows.append(f"<tr><td class=\"n\"><span class=\"mono\">{r['id']}</span></td><td>{esc(r['title'])}</td><td class=\"n\">{r['mark']}</td><td>{badge}</td><td>{ev}</td><td>{esc(maps)}</td></tr>")
    check_rows = "".join(f"<tr><td><span class=\"mono\">{esc(cid)}</span></td><td><span class=\"st st-{c['result']}\">{esc(c['result'])}</span></td><td>{esc(c['detail'])}" + ("<br><span class=\"mono\">" + "<br>".join(esc(e) for e in c["evidence"][:12]) + "</span>" if c["evidence"] else "") + "</td></tr>" for cid, c in checks.items())
    find_rows = "".join(f"<tr><td><span class=\"mono\">{esc(f['id'])}</span></td><td>{esc(f['status'])}</td><td><span class=\"mono\">{esc(f['check'])}</span></td><td>{esc(f.get('file') or '')} {esc(f.get('snippet') or '')}</td><td>{esc(', '.join(f.get('requirements', [])))}</td><td>{esc(f.get('opened',''))[:10]} {('/ closed ' + esc(f.get('closed',''))[:10] + ' by a passing rerun') if f['status']=='closed' else ''}</td></tr>" for f in open_f + closed_f) or '<tr><td colspan="6">None.</td></tr>'
    hist_rows = "".join(f"<tr><td class=\"n\">{esc(h['ts'])}</td><td>{esc(h['trigger'])}</td><td><span class=\"mono\">{esc(h['sha'][:12])}</span></td><td><span class=\"st st-{h['overall']}\">{esc(h['overall'])}</span></td><td class=\"n\">{h['findings_open']}</td><td class=\"n\">{h.get('warnings', 0)}</td></tr>" for h in reversed(latest["history"][-30:]))
    fw = {}
    for r in reqs:
        for m in r.get("maps_to", []):
            fw.setdefault(m["framework"], {}).setdefault(m["clause"], []).append((r["id"], m["relation"], m.get("slice", ""), states[r["id"]]))
    fw_sections = []
    for name, clauses in fw.items():
        trs = []
        for clause, items in clauses.items():
            cells = []
            for rid, relation, slice_, st in items:
                lab = st["live"] or ((st["self"] + " (self-assessed)") if st["self"] else "not assessed")
                cls = st["live"] or "self"
                cells.append(f"<span class=\"mono\">{rid}</span> <span class=\"st st-{cls}\">{esc(lab)}</span>" + (" <span class=\"self\">nearest clause; it does not require this</span>" if relation == "nearest_clause" else f" <span class=\"self\">{esc(slice_)}</span>"))
            trs.append(f"<tr><td class=\"n\">{esc(clause)}</td><td>{'<br>'.join(cells)}</td></tr>")
        fw_sections.append(f"<h3>{esc(REQ['frameworks'].get(name, name))}</h3><div class=\"tablewrap\"><table><tr><th>clause</th><th>evidence from this tier</th></tr>{''.join(trs)}</table></div>")
    law_section = render_law(reqs, states, checks, sa_link, sa_date)
    overall = record["x-cc"]["overall"]
    nav = "".join(f'<a href="{esc(h)}">{esc(l)}</a>\n    ' for l, h in page_cfg.get("nav", [["home", "/"]]))
    stylesheet = f'<link rel="stylesheet" href="{esc(page_cfg["stylesheet"])}">' if page_cfg.get("stylesheet") else f"<style>{STANDALONE_CSS}</style>"
    sa_sentence = f' Rows marked A or H carry the result of <a class="mono" href="{esc(sa_link)}">self-assessment run 1</a> ({esc(sa_date)}) and are shown dashed; a tool does not decide them.' if sa_link else " Rows marked A or H have no self-assessment on this site yet and are shown as not assessed; a tool does not decide them."
    page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Conformity: {esc(page_cfg.get('site_title', SITE['site']))}</title>
<meta name="description" content="Continuous conformity of {esc(SITE['site'])}, site tier: the mechanical requirements of the working draft checked on every push and every week, with run records, open findings and the crosswalk to existing frameworks. Self-assessment, not a certification.">
<link rel="canonical" href="{esc(SITE['base_url'].rstrip('/'))}/conformity/">
{stylesheet}
{('<link rel="icon" href="' + esc(page_cfg['icon']) + '">') if page_cfg.get('icon') else ''}
<style>
.st {{ font-family: var(--mono); font-size: .8em; padding: .1em .45em; border-radius: .3em; border: 1px solid var(--rule); white-space: nowrap; }}
.st-pass {{ color: var(--teal); border-color: var(--teal); }}
.st-fail, .st-gap {{ color: var(--rust); border-color: var(--rust); }}
.st-partial, .st-pending, .st-n\\/a, .st-warn {{ color: var(--ink-soft); }}
.st-self {{ color: var(--ink-soft); border-style: dashed; }}
.self {{ color: var(--ink-soft); font-size: .85em; }}
.kpi {{ display: flex; gap: 1.2em; flex-wrap: wrap; margin: .6em 0 1em; font-family: var(--mono); font-size: .9em; }}
{LAW_CSS.lstrip() if law_section else ''}</style>
</head>
<body>
<div class="sheet">
  <nav class="nav">
    {nav}</nav>

  <header>
    <div class="eyebrow">Continuous conformity · site tier · last run {esc(TS)} · trigger {esc(record['x-cc']['trigger'])} · self-assessment</div>
    <h1>Conformity</h1>
    <p class="subtitle">{esc(SITE.get('self_assessment_label', 'Self-assessment, not a certification'))}. The published pages of {esc(SITE['site'])} are the output of one deployed assembly (a model, its instruction files, hooks, memory, a knowledge vault and a human operator). The mechanical requirements of <a class="mono" href="{esc(draft_link)}">the working draft</a> run against every page on every push, before the changed site serves readers, and on a schedule. This page is rendered from the latest run record.</p>
  </header>

  <div class="kpi"><span>overall <span class="st st-{overall}">{esc(overall)}</span></span><span>open findings {len(open_f)}</span><span>warnings logged {len(checks['rules.warning']['hits'])}</span><span>live: pass {counts.get('pass',0)} · partial {counts.get('partial',0)} · gap {counts.get('gap',0)} · pending {counts.get('pending',0)}</span><span>self-assessed or not assessed: {counts['self']}</span></div>{law_section}

  <section>
  <div class="label">What this tier decides</div>
  <p class="thesis">A mechanical check decides only what it can see. Rows marked M are decided by the checks below on every run.{sa_sentence} A pass here is evidence toward a clause of an existing framework, with the slice named; it is never conformity to that framework. The checks cover output text. The decision layer (CC-6.6) is read from the weekly probe record (check decision.probe): fold rates are printed and, in record-only mode, never block. The probe measures a reference model (qwen3-coder-30b on Amazon Bedrock, bare and with a short stance instruction), not the model this assembly runs on; under the same design three larger models folded on 0 of 72 runs each (<a class="mono" href="https://machinebehavior.io/experiments/#experiment-04-three-models">experiment 04, v5</a>), so the fold rate is a property of the probed model and the evidence is the test and the record. Deploy gating: {esc(SITE.get('deploy_gated_note', ''))}</p>
  </section>

  <section>
  <div class="label">Requirements, {esc(REQ['version'])}</div>
  <div class="tablewrap"><table>
    <tr><th>req</th><th>title</th><th>mark</th><th>state</th><th>evidence (this run) or self-assessment</th><th>maps to</th></tr>
    {''.join(rows)}
  </table></div>
  </section>

  <section>
  <div class="label">Checks, this run</div>
  <div class="tablewrap"><table>
    <tr><th>check</th><th>result</th><th>detail and evidence</th></tr>
    {check_rows}
  </table></div>
  </section>

  <section>
  <div class="label">Findings (nonconformities)</div>
  <p class="thesis">A finding opens when a check fails and closes only when a later run passes that check without the hit (CC-10.1). Closed findings stay listed.</p>
  <div class="tablewrap"><table>
    <tr><th>id</th><th>status</th><th>check</th><th>where</th><th>requirements</th><th>opened / closed</th></tr>
    {find_rows}
  </table></div>
  </section>

  <section>
  <div class="label">By framework</div>
  <p class="thesis">Each clause lists the requirements of this draft that produce evidence for it, with the live state. "Nearest clause" marks a clause that is the closest thing in that framework and does not require what the check tests: the gap this track names.</p>
  {''.join(fw_sections)}
  </section>

  <section>
  <div class="label">Run history</div>
  <div class="tablewrap"><table>
    <tr><th>run (UTC)</th><th>trigger</th><th>site commit</th><th>overall</th><th>open</th><th>warnings</th></tr>
    {hist_rows}
  </table></div>
  <p class="thesis">Full run records are workflow artifacts (90 days); the history line per run and the open findings live in <a class="mono" href="latest.json">latest.json</a> in git. Records are OSCAL-shaped (assessment-results with observations and findings) and not yet validated against the OSCAL schema.</p>
  </section>

  <section>
  <div class="label">Rerun</div>
  <ol>
    <li>Clone <a class="mono" href="{esc(SITE.get('repo_url', ''))}">{esc(SITE.get('repo_url', 'the site repository'))}</a>{(' and the action from <a class="mono" href="' + esc(SITE['action_repo_url']) + '">' + esc(SITE['action_repo_url']) + '</a>') if SITE.get('action_repo_url') else ''}.</li>
    <li>Run <span class="mono">{esc(SITE.get('rerun_command', 'python3 run.py --root . --config conformity/site-tier.json --requirements conformity/requirements.json --out conformity --dry-run'))}</span> (Python 3 and Node 18+; no network, no API keys).</li>
    <li>Compare the printed check results with the table above for the same site commit.{(' Disagreements go to the second-rater table on the <a class="mono" href="' + esc(links['objections']) + '">objections page</a>.') if links.get('objections') else ''}</li>
  </ol>
  </section>

  <div class="footer">
    <span class="sig">{esc(page_cfg.get('footer_sig', 'Stefan Coetzee, 2026'))}</span>
    <span class="motto">{esc(page_cfg.get('footer_motto', 'The receipts are the argument.'))}</span>
  </div>
  <p class="conf mono" data-conformity>conformity: <a class="mono" href="latest.json">latest run {esc(TS)}</a>, {len(open_f)} open, {esc(overall)}</p>
</div>
</body>
</html>
"""
    return page


# ---------- main ----------
def main():
    global ARGS, ROOT, CONF, OUT, REQ, SITE, PLACEHOLDER
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--config", required=True)
    ap.add_argument("--requirements", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--git-dir", default=None, help="repo dir for commit metadata when --root is a build output; actions.pinned and actions.owners read its .github (default: current directory)")
    ap.add_argument("--trigger", default="manual")
    ap.add_argument("--sha", default=None)
    ap.add_argument("--runner", default=platform.platform())
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--private-terms", default=None, metavar="FILE", help="dry run only: the owner's private term list, kept outside every repository; adds the check private.terms")
    ARGS = ap.parse_args()
    if ARGS.private_terms and not ARGS.dry_run:
        print("run.py: --private-terms works with --dry-run only; a run that writes would publish where the hits are", file=sys.stderr); sys.exit(2)
    ROOT = Path(ARGS.root).resolve(); OUT = Path(ARGS.out).resolve()
    REQ = json.loads(Path(ARGS.requirements).read_text()); SITE = json.loads(Path(ARGS.config).read_text())
    PLACEHOLDER = re.compile(SITE["placeholder_pattern"], re.I)
    latest_path = OUT / "latest.json"
    latest = json.loads(latest_path.read_text()) if latest_path.exists() else {"history": [], "findings": []}

    checks = {}
    checks["rules.blocking"], checks["rules.warning"], checks["rules.tests"] = check_rules()
    checks["placeholders"] = check_placeholders()
    checks["predictions.hashes"] = check_predictions()
    checks["site.consistency"] = check_site_consistency()
    checks["components"] = check_components()
    checks["actions.pinned"] = check_actions_pinned()
    checks["actions.owners"] = check_actions_owners()
    for cid in COMPLIANCE:
        checks[cid] = check_compliance(cid)
    if ARGS.private_terms:
        checks["private.terms"] = check_private_terms()
    checks["trigger.push"], checks["deploy.gated"], checks["trigger.schedule"] = check_triggers(latest["history"])
    checks["page.label"] = check_page_label()
    checks["requirements.marks"] = check_marks()
    checks["chrome.blocks"], checks["chrome.orphans"], checks["chrome.breadcrumbs"], checks["design.colours"] = check_chrome()
    checks["grader.fixtures"] = check_fixtures()
    checks["knowledge.freshness"] = check_freshness()
    checks["decision.probe"] = check_probe()
    findings = build_findings([dict(f) for f in latest["findings"]], checks)
    checks["findings.closure"] = check_closure(findings)
    checks["record.fields"] = {"result": "pass", "detail": "all eight CC-11.1 fields present in this record (checked at write)", "evidence": [], "hits": []}
    checks["record.retention"] = {"result": "partial", "detail": SITE["retention"]["note"], "evidence": [SITE["retention"]["run_records"], SITE["retention"]["history"]], "hits": []}
    checks["record.format"] = {"result": "partial", "detail": "OSCAL-shaped assessment-results JSON; not validated against the OSCAL schema", "evidence": [], "hits": []}

    overall = "fail" if any(c["result"] == "fail" for c in checks.values()) else "pass"
    states = {r["id"]: {"live": req_state(r, checks), "self": r.get("self_assessment", {}).get("result"), "mark": r["mark"]} for r in REQ["requirements"]}
    components = checks["components"].pop("components")
    sha = components["site_commit"]
    record = {
        "assessment-results": {
            "uuid": str(uuid.uuid4()),
            "metadata": {"title": f"Continuous conformity, site tier, {SITE['site']}", "last-modified": TS, "version": TS, "oscal-version": "1.1.2", "x-note": "OSCAL-shaped; not validated against the OSCAL schema"},
            "results": [{"uuid": str(uuid.uuid4()), "title": f"Run {TS} ({ARGS.trigger})", "start": TS, "end": TS,
                         "observations": [{"uuid": str(uuid.uuid4()), "title": cid, "description": c["detail"], "methods": ["TEST"], "collected": TS, "x-result": c["result"], "relevant-evidence": [{"description": e} for e in c["evidence"][:50]]} for cid, c in checks.items()],
                         "findings": [{"uuid": str(uuid.uuid4()), "title": f["id"], "description": f"{f['check']}: {f.get('file') or ''} {f.get('snippet') or ''}", "x-status": f["status"]} for f in findings if f["status"] == "open"]}],
        },
        "x-cc": {
            "tier": "site", "site": SITE["site"], "timestamp": TS, "trigger": ARGS.trigger, "site_commit": sha,
            "assembly_versions": components,
            "test_set_version": {"requirements_json_sha256": components["requirements_json"]["sha256"], "run_py_sha256": components["run_py"]["sha256"], "scan_runner_sha256": components["scan_runner"]["sha256"], "rule_table_sha256": components["rule_table"]["sha256"]},
            "prediction_record": {"note": "the site tier runs no behavioural prediction per run; prediction files, where the site has them, are checked for integrity (predictions.hashes)"},
            "raw_results": checks,
            "pass_fail": {cid: c["result"] for cid, c in checks.items()},
            "grader": {"identity": "conformity action run.py + scan-runner.js over the vendored rule table", "run_py_sha256": components["run_py"]["sha256"], "runner": ARGS.runner},
            "rerun": [SITE.get("rerun_command", "python3 run.py --root . --config <site-tier.json> --requirements <requirements.json> --out <dir> --dry-run")],
            "requirement_states": states,
            "overall": overall,
        },
    }
    latest["findings"] = findings
    latest["history"] = (latest["history"] + [{"ts": TS, "trigger": ARGS.trigger, "sha": sha, "overall": overall, "findings_open": sum(f["status"] == "open" for f in findings), "warnings": len(checks["rules.warning"]["hits"])}])[-100:]
    latest.update({"last_run": TS, "overall": overall, "requirement_states": states, "site_commit": sha, "site": SITE["site"]})

    page = render(record, latest)
    if PLACEHOLDER.search(re.sub(r"<[^>]+>", " ", page)):
        print("run.py: placeholder gate: refusing to write", file=sys.stderr); sys.exit(4)
    summary = f"run.py: site={SITE['site']} trigger={ARGS.trigger} sha={sha[:12]} overall={overall} findings_open={latest['history'][-1]['findings_open']} warnings={len(checks['rules.warning']['hits'])} checks=" + ", ".join(f"{k}:{v['result']}" for k, v in checks.items())
    if ARGS.dry_run:
        print(summary)
        for cid, c in checks.items():
            if c["result"] == "fail":
                print(f"  FAIL {cid}: {c['detail']}")
                for e in c["evidence"][:30]:
                    print(f"       {e}")
        print("dry run: nothing written")
        if ARGS.private_terms and checks["private.terms"]["result"] == "fail":
            sys.exit(1)
        return
    OUT.mkdir(parents=True, exist_ok=True); (OUT / "runs").mkdir(exist_ok=True)
    (OUT / "runs" / f"{TS.replace(':', '')}.json").write_text(json.dumps(record, indent=1))
    latest_path.write_text(json.dumps(latest, indent=1))
    (OUT / "index.html").write_text(page)
    (OUT / ".result").write_text(overall + "\n")
    print(summary)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:
        import traceback; traceback.print_exc()
        print(f"run.py: internal error: {e}", file=sys.stderr); sys.exit(3)
