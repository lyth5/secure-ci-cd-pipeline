#!/usr/bin/env python3
"""Generates dashboard.json (provisioned into Grafana via a ConfigMap labelled grafana_dashboard=1)."""
import json
from pathlib import Path

DS = {"type": "prometheus", "uid": "${datasource}"}


def stat(pid, title, expr, x, unit="short", no_value="n/a", thresholds=None, decimals=None):
    d = {"unit": unit, "noValue": no_value,
         "thresholds": thresholds or {"mode": "absolute", "steps": [{"color": "blue", "value": None}]}}
    if decimals is not None:
        d["decimals"] = decimals
    return {"id": pid, "type": "stat", "title": title, "datasource": DS,
            "gridPos": {"h": 4, "w": 4, "x": x, "y": 0},
            "targets": [{"refId": "A", "expr": expr, "instant": True}],
            "fieldConfig": {"defaults": d, "overrides": []},
            "options": {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
                        "colorMode": "value", "graphMode": "none", "textMode": "auto"}}


def series(pid, title, expr, legend, x, unit="short"):
    return {"id": pid, "type": "timeseries", "title": title, "datasource": DS,
            "gridPos": {"h": 8, "w": 12, "x": x, "y": 4},
            "targets": [{"refId": "A", "expr": expr, "legendFormat": legend}],
            "fieldConfig": {"defaults": {"unit": unit}, "overrides": []},
            "options": {"legend": {"displayMode": "list", "placement": "bottom"}}}


fail = {"mode": "absolute", "steps": [{"color": "green", "value": None},
                                      {"color": "yellow", "value": 0.15}, {"color": "red", "value": 0.3}]}
note = ("**Definitions (proxies).** Deployment = successful Release workflow run on `main` (build, scan, SBOM, "
        "sign), not a rollout to the cluster. Lead time = pull request opened to Release finished. Change failure "
        "rate = failed / completed Release runs over 30 days (a blocked gate counts as a failure). Time to restore "
        "= first failed Release to the next successful one. Source: GitHub Actions API via `dora-exporter`.")

panels = [
    stat(1, "Releases (30d, success)", 'dora_deployments{result="success"}', 0, decimals=0),
    stat(2, "Deployment frequency / day", "dora_deployment_frequency_per_day", 4, decimals=2),
    stat(3, "Lead time (median)", 'dora_lead_time_seconds{stat="median"}', 8, unit="s"),
    stat(4, "Change failure rate", "dora_change_failure_rate", 12, unit="percentunit", thresholds=fail),
    stat(5, "Time to restore (median)", "dora_time_to_restore_seconds", 16, unit="s", no_value="no failures"),
    stat(6, "Time since last release", "time() - dora_last_deployment_timestamp_seconds", 20, unit="s"),
    series(7, "Lead time", "dora_lead_time_seconds", "{{stat}}", 0, unit="s"),
    series(8, "Releases in window by result", "dora_deployments", "{{result}}", 12),
    {"id": 9, "type": "text", "title": "How these are measured",
     "gridPos": {"h": 5, "w": 24, "x": 0, "y": 12}, "options": {"mode": "markdown", "content": note}},
]

dashboard = {
    "uid": "dora-metrics", "title": "DORA metrics (secure CI/CD pipeline)", "schemaVersion": 39, "version": 1,
    "editable": True, "refresh": "1m", "time": {"from": "now-7d", "to": "now"}, "tags": ["dora", "ci-cd"],
    "templating": {"list": [{"name": "datasource", "type": "datasource", "query": "prometheus",
                             "label": "Data source", "current": {}, "hide": 0}]},
    "panels": panels,
}

out = Path(__file__).with_name("dashboard.json")
out.write_text(json.dumps(dashboard, indent=1) + "\n")
print(f"wrote {out} ({len(panels)} panels)")
