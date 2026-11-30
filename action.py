#!/usr/bin/env python3
"""The Tapscribe GitHub Action (stdlib only).

1. Downloads tapscribe_ci.py from the team's own Tapscribe server, so it always matches that server.
2. Runs it with the action's inputs: start (or follow) the run, wait, write JUnit XML, the job summary and outputs.
3. On pull requests, comments with the result (one comment per check, updated on each push).
4. Exits with tapscribe_ci's code: 0 passed, 1 failed, 2 couldn't start, 3 timed out.

Inputs arrive as TS_* environment variables (see action.yml), never on a shell command line.
"""
import hashlib, html, importlib.util, json, os, re, sys, urllib.error, urllib.parse, urllib.request

MARK = "<!-- tapscribe-action:{} -->"
MAX_ROWS = 25


def inp(name, default=""):
    return (os.environ.get("TS_" + name.upper().replace("-", "_")) or default).strip()


def lines(name):
    return [x.strip() for x in (os.environ.get("TS_" + name.upper().replace("-", "_")) or "").splitlines() if x.strip()]


def notice(kind, msg):
    print(f"::{kind} title=Tapscribe::{msg.replace('%', '%25').replace(chr(13), '%0D').replace(chr(10), '%0A')}", flush=True)


def output(**kv):
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            for k, v in kv.items(): f.write(f"{k}={v}\n")


class Stop(Exception):
    """a problem that ends the action with a clear message (exit 2)"""


# ------------------------------------------------------------------ getting tapscribe_ci.py
def download_ci(server, project, token, folder):
    url = f"{server.rstrip('/')}/api/projects/{urllib.parse.quote(project, safe='')}/ci/tapscribe_ci.py"
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}", "User-Agent": "tapscribe-action"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r: body = r.read()
    except urllib.error.HTTPError as e:
        why = {401: "the token was refused: it may be mistyped, expired or revoked",
               403: "the token can't read run results (tick “Read run results” when creating it)",
               404: "check the project key, and that the server is Tapscribe Server 2026.11 or newer"}.get(e.code, e.reason)
        raise Stop(f"Couldn't get the Tapscribe CI command from {server}: {why} (HTTP {e.code}).") from None
    except urllib.error.URLError as e:
        raise Stop(f"Can't reach {server}: {e.reason}. Is it reachable from GitHub's runners?") from None
    if b"TAPSCRIBE CI" not in body[:400]:
        raise Stop(f"{server} didn't answer like a Tapscribe server. Check the server input.")
    path = os.path.join(folder, "tapscribe_ci.py")
    with open(path, "wb") as f: f.write(body)
    return path


def load(path):
    spec = importlib.util.spec_from_file_location("tapscribe_ci", path)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


# ------------------------------------------------------------------ the command line for tapscribe_ci
def arguments(junit, result):
    run_id = inp("run-id")
    wait = inp("wait", "true").lower() != "false"
    if run_id:
        args = ["wait", run_id]
    else:
        args = ["run"]
        if inp("suite"): args += ["--suite", inp("suite")]
        for t in lines("tests"): args += ["--test", t]
        for k in ("apk", "build-id", "channel", "pool", "serial", "browser", "engine", "screen"):
            if inp(k): args += [f"--{k}", inp(k)]
        if inp("latest-build").lower() == "true": args.append("--latest-build")
        for v in lines("variables"): args += ["--var", v]
        if inp("priority", "0") not in ("", "0"): args += ["--priority", inp("priority")]
        if not wait: return args + ["--no-wait"]
    return args + ["--timeout", inp("timeout", "3600"), "--junit", junit, "--result-json", result]


# ------------------------------------------------------------------ the pull request comment
def cell(s, limit=160):
    """text from Tapscribe as safe Markdown: no HTML, no table breaks, no @mentions, kept short"""
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    if len(s) > limit: s = s[:limit - 1] + "…"
    return html.escape(s, quote=False).replace("|", "\\|").replace("@", "@​").replace("`", "'")


def secs(s):
    if not s: return ""
    s = int(round(s)); return f"{s // 60}m {s % 60:02d}s" if s >= 60 else f"{s}s"


def failed_at(t):
    return next((s.get("caption") for s in t.get("steps") or [] if not s.get("ok", True)), "") or ""


def what(project):
    if inp("suite"): return inp("suite")
    names = lines("tests")
    if names: return names[0] if len(names) == 1 else f"{len(names)} tests"
    return project


def comment_body(run, key, project):
    tests = run.get("tests") or []
    bad = [t for t in tests if t.get("status") == "failed"]
    good = [t for t in tests if t.get("status") == "passed"]
    other = [t for t in tests if t.get("status") not in ("passed", "failed")]
    status = run.get("status", "")
    icon = {"passed": "✅", "failed": "❌"}.get(status, "⚠️")
    head = {"passed": "passed", "failed": f"failed: {len(bad)} of {len(tests)} tests", "timed out": "didn't finish in time"}.get(status, status)
    url = run.get("url", "")
    sub = " · ".join(x for x in (f"Run [{cell(run.get('label') or 'link')}]({url})" if url else "",
                                 f"build {cell(run['build'])}" if run.get("build") else "",
                                 (run.get("device") or {}).get("model") and cell(run["device"]["model"]),
                                 secs(run.get("secs"))) if x)
    out = [MARK.format(key), f"### {icon} Tapscribe: {cell(what(project))} {head}", sub, ""]
    if bad:
        out += ["| Test | Failed at | Error |", "|---|---|---|"]
        out += [f"| {cell(t.get('name'))} | {cell(failed_at(t))} | {cell((t.get('error') or '').splitlines()[0] if t.get('error') else '')} |"
                for t in bad[:MAX_ROWS]]
        if len(bad) > MAX_ROWS: out.append(f"\n…and {len(bad) - MAX_ROWS} more.")
        out.append("")
    if other: out += [f"Not run: {', '.join(cell(t.get('name'), 80) for t in other[:MAX_ROWS])}", ""]
    if good:
        out += [f"<details><summary>{len(good)} passed</summary>", "",
                "\n".join(f"- {cell(t.get('name'), 120)}" + (f" ({secs(t.get('secs'))})" if t.get("secs") else "") for t in good[:100]),
                "", "</details>", ""]
    if url: out.append(f"Every step's screenshot is on [the run's page]({url}).")
    return "\n".join(out)[:60000]


def github(method, path, body=None):
    api = os.environ.get("GITHUB_API_URL", "https://api.github.com").rstrip("/")
    req = urllib.request.Request(api + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": f"Bearer {inp('github-token')}", "Accept": "application/vnd.github+json",
                                          "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "tapscribe-action",
                                          **({"Content-Type": "application/json"} if body is not None else {})})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read() or b"null")


def pull_request_number():
    try:
        with open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8") as f: ev = json.load(f)
    except (KeyError, OSError, ValueError): return None
    return (ev.get("pull_request") or {}).get("number")


def comment(run, project):
    """one comment per check on the pull request: posted when it fails (or always), then kept up to date"""
    mode = inp("comment-on-pr", "failures").lower()
    pr = pull_request_number()
    if mode == "never" or not pr or not inp("github-token") or not os.environ.get("GITHUB_REPOSITORY"): return
    key = hashlib.sha1("\n".join((project, inp("suite"), *lines("tests"), os.environ.get("GITHUB_WORKFLOW", ""),
                                  os.environ.get("GITHUB_JOB", ""))).encode()).hexdigest()[:12]
    repo = os.environ["GITHUB_REPOSITORY"]
    try:
        mine = None
        for page in range(1, 11):
            batch = github("GET", f"/repos/{repo}/issues/{pr}/comments?per_page=100&page={page}")
            mine = next((c for c in batch if (c.get("body") or "").startswith(MARK.format(key))
                         and (c.get("user") or {}).get("type") == "Bot"), None) or mine
            if len(batch) < 100: break
        if not mine and mode != "always" and run.get("status") == "passed": return
        body = comment_body(run, key, project)
        if mine: github("PATCH", f"/repos/{repo}/issues/comments/{mine['id']}", {"body": body})
        else: github("POST", f"/repos/{repo}/issues/{pr}/comments", {"body": body})
    except urllib.error.HTTPError as e:
        why = (" Pull requests from forks get a read-only token." if e.code in (403, 404) else "")
        notice("warning", f"Couldn't comment on the pull request (HTTP {e.code}). Give the workflow "
                          f"“permissions: pull-requests: write”, or set comment-on-pr: never.{why}")
    except (urllib.error.URLError, OSError, ValueError) as e:
        notice("warning", f"Couldn't comment on the pull request: {e}")


# ------------------------------------------------------------------ the action
def main():
    server, token, project = inp("server"), inp("token"), inp("project")
    try:
        missing = [n for n, v in (("server", server), ("token", token), ("project", project)) if not v]
        if missing: raise Stop(f"Set the {', '.join(missing)} input{'s' if len(missing) > 1 else ''} (see the action's README).")
        if not inp("suite") and not lines("tests") and not inp("run-id"): raise Stop("Say what to run: the suite input, tests, or run-id.")
        if not server.startswith(("https://", "http://")): server = "https://" + server
        print(f"::add-mask::{token}", flush=True)
        folder = os.path.join(os.environ.get("RUNNER_TEMP") or ".", "tapscribe")
        os.makedirs(folder, exist_ok=True)
        ci = load(download_ci(server, project, token, folder))
    except Stop as e:
        notice("error", str(e)); return 2
    os.environ.update(TAPSCRIBE_SERVER=server, TAPSCRIBE_TOKEN=token, TAPSCRIBE_PROJECT=project)
    junit, result = os.path.join(folder, "tapscribe-junit.xml"), os.path.join(folder, "tapscribe-result.json")
    for f in (junit, result):
        if os.path.exists(f): os.remove(f)                 # never report an earlier step's results as this one's
    code = ci.main(arguments(junit, result))
    run = None
    if os.path.exists(result):
        with open(result, encoding="utf-8") as f: run = json.load(f)
        label = re.sub(r"[^\w.-]", "-", str(run.get("label") or run.get("id") or "run"))
        output(junit=junit if os.path.exists(junit) else "", result=result, artifact=f"tapscribe-{label}")
        comment(run, project)
    return code


if __name__ == "__main__":
    sys.exit(main())
