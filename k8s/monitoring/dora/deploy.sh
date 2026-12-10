#!/usr/bin/env bash
# Deploys the DORA exporter and its Grafana dashboard into the monitoring namespace.
# Usage: PY_IMAGE=python@sha256:<digest> bash k8s/monitoring/dora/deploy.sh
set -euo pipefail
cd "$(dirname "$0")"
: "${PY_IMAGE:?set PY_IMAGE to a digest-pinned python image, e.g. python@sha256:...}"

kubectl -n monitoring create configmap dora-exporter-src \
  --from-file=dora_exporter.py --dry-run=client -o yaml | kubectl apply -f -

sed "s|@@PY_IMAGE@@|${PY_IMAGE}|" exporter.yaml | kubectl apply -f -

kubectl -n monitoring create configmap dora-dashboard \
  --from-file=dora.json=dashboard.json --dry-run=client -o yaml \
  | kubectl label --local -f - grafana_dashboard=1 -o yaml | kubectl apply -f -

kubectl -n monitoring rollout restart deploy/dora-exporter
kubectl -n monitoring rollout status deploy/dora-exporter --timeout=120s
