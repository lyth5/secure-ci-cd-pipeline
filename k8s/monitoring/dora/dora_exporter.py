#!/usr/bin/env python3
"""DORA-style delivery metrics for one GitHub Actions workflow, exposed as Prometheus metrics.

Standard library only (no third-party dependencies). Reads the public GitHub REST API;
an optional GITHUB_TOKEN environment variable only raises the rate limit.

Definitions (proxies, documented in the project report):
  deployment        = a completed run of the Release workflow on main (build, scan, SBOM, sign)
  lead time         = pull-request creation (or commit time if no PR) -> successful Release finished
  change failure    = failed Release runs / (successful + failed) in the window
  time to restore   = first failed Release of a streak -> next successful Release
"""
import argparse
import json
import os
import statistics
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

API = "https://api.github.com"
WINDOW_DAYS = 30


def parse_ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def compute(runs, pr_created, now, window_days=WINDOW_DAYS):
    """Pure function: list of run dicts -> metrics dict (None means 'not enough data')."""
    since = now - timedelta(days=window_days)
    done = sorted((r for r in runs if r["conclusion"] in ("success", "failure")),
                  key=lambda r: parse_ts(r["created_at"]))
    win = [r for r in done if parse_ts(r["created_at"]) >= since]
    ok = [r for r in win if r["conclusion"] == "success"]
    bad = [r for r in win if r["conclusion"] == "failure"]

    lead = []
    for r in ok:
        start = pr_created.get(r["head_sha"]) or r["commit_ts"]
        lead.append((parse_ts(r["updated_at"]) - parse_ts(start)).total_seconds())

    restore, open_failures = [], 0
    for i, r in enumerate(done):
        if r["conclusion"] != "failure" or parse_ts(r["created_at"]) < since:
            continue
        if i > 0 and done[i - 1]["conclusion"] == "failure":
            continue  # only the first failure of a streak starts the clock
        nxt = next((x for x in done[i + 1:] if x["conclusion"] == "success"), None)
        if nxt:
            restore.append((parse_ts(nxt["updated_at"]) - parse_ts(r["updated_at"])).total_seconds())
        else:
            open_failures += 1

    succ_all = [r for r in done if r["conclusion"] == "success"]
    return {
        "window_days": window_days,
        "deployments_success": len(ok),
        "deployments_failed": len(bad),
        "deployment_frequency_per_day": len(ok) / window_days,
        "change_failure_rate": (len(bad) / len(win)) if win else None,
        "lead_time_median_seconds": statistics.median(lead) if lead else None,
        "lead_time_last_seconds": lead[-1] if lead else None,
        "mttr_median_seconds": statistics.median(restore) if restore else None,
        "open_failures": open_failures,
        "last_deployment_timestamp": parse_ts(succ_all[-1]["updated_at"]).timestamp() if succ_all else None,
    }


def render(m, last_refresh, errors):
    out = []

    def gauge(name, help_text, series):
        series = [(lbl, v) for lbl, v in series if v is not None]
        if not series:
            return
        out.append(f"# HELP {name} {help_text}")
        out.append(f"# TYPE {name} gauge")
        for lbl, v in series:
            out.append(f"{name}{lbl} {v}")

    gauge("dora_deployments", "Completed Release runs on main in the window, by result",
          [('{result="success"}', m["deployments_success"]), ('{result="failure"}', m["deployments_failed"])])
    gauge("dora_deployment_frequency_per_day", "Successful releases per day over the window",
          [("", round(m["deployment_frequency_per_day"], 6))])
    gauge("dora_change_failure_rate", "Failed releases / completed releases in the window (0..1)",
          [("", m["change_failure_rate"])])
    gauge("dora_lead_time_seconds", "PR opened (or commit) to successful release finished",
          [('{stat="median"}', m["lead_time_median_seconds"]), ('{stat="last"}', m["lead_time_last_seconds"])])
    gauge("dora_time_to_restore_seconds", "Median time from first failed release to next success",
          [("", m["mttr_median_seconds"])])
    gauge("dora_open_failures", "Failure streaks with no later successful release",
          [("", m["open_failures"])])
    gauge("dora_last_deployment_timestamp_seconds", "Unix time of the last successful release",
          [("", m["last_deployment_timestamp"])])
    gauge("dora_window_days", "Length of the aggregation window in days", [("", m["window_days"])])
    gauge("dora_exporter_last_refresh_timestamp_seconds", "Unix time of the last successful refresh",
          [("", last_refresh)])
    out.append("# HELP dora_exporter_errors_total Refresh errors since start")
    out.append("# TYPE dora_exporter_errors_total counter")
    out.append(f"dora_exporter_errors_total {errors}")
    return "\n".join(out) + "\n"


def get_json(url, token=None):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "dora-exporter"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=20) as resp:
        return json.load(resp)


def fetch_runs(repo, workflow, token):
    url = (f"{API}/repos/{repo}/actions/workflows/{workflow}/runs"
           f"?branch=main&event=push&status=completed&per_page=100")
    data = get_json(url, token)
    runs = []
    for r in data.get("workflow_runs", []):
        runs.append({
            "conclusion": r.get("conclusion"),
            "created_at": r["created_at"],
            "updated_at": r["updated_at"],
            "head_sha": r["head_sha"],
            "commit_ts": (r.get("head_commit") or {}).get("timestamp") or r["created_at"],
        })
    return runs


def lookup_prs(repo, runs, cache, token, budget=40):
    for r in runs:
        sha = r["head_sha"]
        if sha in cache or budget <= 0:
            continue
        budget -= 1
        try:
            prs = get_json(f"{API}/repos/{repo}/commits/{sha}/pulls", token)
            cache[sha] = prs[0]["created_at"] if prs else None
        except Exception as exc:  # rate limit etc.: fall back to commit time, retry next refresh
            print(f"warn: PR lookup failed for {sha[:7]}: {exc}", file=sys.stderr)
            break
    return {k: v for k, v in cache.items() if v}


class State:
    def __init__(self):
        self.lock = threading.Lock()
        self.body = "# no data yet\n"
        self.errors = 0
        self.last_ok = None


def refresh(args, state, pr_cache):
    try:
        runs = fetch_runs(args.repo, args.workflow, args.token)
        prs = lookup_prs(args.repo, runs, pr_cache, args.token)
        metrics = compute(runs, prs, datetime.now(timezone.utc))
        with state.lock:
            state.last_ok = time.time()
            state.body = render(metrics, state.last_ok, state.errors)
    except Exception as exc:
        with state.lock:
            state.errors += 1
        print(f"error: refresh failed: {exc}", file=sys.stderr)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=os.environ.get("REPO", "lyth5/secure-ci-cd-pipeline"))
    ap.add_argument("--workflow", default=os.environ.get("WORKFLOW", "release.yml"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")))
    ap.add_argument("--interval", type=int, default=int(os.environ.get("INTERVAL", "300")))
    ap.add_argument("--once", action="store_true", help="print metrics once and exit")
    args = ap.parse_args()
    args.token = os.environ.get("GITHUB_TOKEN") or None

    state, pr_cache = State(), {}
    if args.once:
        refresh(args, state, pr_cache)
        sys.stdout.write(state.body)
        return 0 if state.last_ok else 1

    def loop():
        while True:
            refresh(args, state, pr_cache)
            time.sleep(args.interval)

    threading.Thread(target=loop, daemon=True).start()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/metrics":
                with state.lock:
                    body = state.body.encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; version=0.0.4")
            elif self.path == "/healthz":
                body = b"ok\n"
                self.send_response(200)
                self.send_header("Content-Type", "text/plain")
            else:
                body = b"not found\n"
                self.send_response(404)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    ThreadingHTTPServer(("0.0.0.0", args.port), Handler).serve_forever()


if __name__ == "__main__":
    sys.exit(main())
