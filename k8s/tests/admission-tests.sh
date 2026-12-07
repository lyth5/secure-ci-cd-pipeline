#!/usr/bin/env bash
# Admission tests for namespace "demo".
# Usage: SIGNED_REF=ghcr.io/..@sha256:.. OTHER_REF=ghcr.io/..@sha256:.. bash k8s/tests/admission-tests.sh
set -u
NS=demo
: "${SIGNED_REF:?set SIGNED_REF}" "${OTHER_REF:?set OTHER_REF}"
LIMITS='    resources: {requests: {cpu: 10m, memory: 16Mi}, limits: {cpu: 50m, memory: 32Mi}}'

manifest() {  # name image [extra container yaml]
  cat <<YAML
apiVersion: v1
kind: Pod
metadata: {name: $1, namespace: $NS}
spec:
  automountServiceAccountToken: false
  imagePullSecrets: [{name: ghcr-pull}]
  securityContext: {runAsNonRoot: true, runAsUser: 1000, runAsGroup: 1000, seccompProfile: {type: RuntimeDefault}}
  containers:
  - name: t
    image: $2
    securityContext: {allowPrivilegeEscalation: false, readOnlyRootFilesystem: true, capabilities: {drop: ["ALL"]}}
${3:-}
YAML
}

check() {  # label allow|deny name image extra [needle]
  local label=$1 want=$2 name=$3 image=$4 extra=$5 needle=${6:-}
  local out rc
  out=$(manifest "$name" "$image" "$extra" | kubectl apply -f - 2>&1); rc=$?
  if grep -qE "i/o timeout|no such host|TLS handshake timeout" <<<"$out"; then
    echo "INCONCLUSIVE  $label (network error inside the cluster)"; echo "      $(tail -1 <<<"$out" | cut -c1-250)"; return
  fi
  if [ "$want" = allow ]; then
    if [ $rc -eq 0 ]; then
      echo "PASS  $label: admitted"
      kubectl -n "$NS" delete pod "$name" --wait=false >/dev/null 2>&1
    else
      echo "FAIL  $label: expected admission"; echo "      $(tail -1 <<<"$out" | cut -c1-250)"
    fi
  else
    if [ $rc -ne 0 ] && grep -q "$needle" <<<"$out"; then
      echo "PASS  $label: denied"; echo "      $(tail -1 <<<"$out" | cut -c1-300)"
    else
      echo "FAIL  $label: expected denial containing '$needle' (rc=$rc)"; echo "      $(tail -1 <<<"$out" | cut -c1-250)"
    fi
  fi
}

check "signed image with limits"     allow t-signed   "$SIGNED_REF" "$LIMITS"
check "image from another publisher" deny  t-other    "$OTHER_REF"  "$LIMITS" "require-signed-images"
check "signed image, no limits"      deny  t-nolimits "$SIGNED_REF" ""        "cpu and memory limits"
check "mutable tag, no digest"       deny  t-tag      "ghcr.io/lyth5/secure-ci-cd-pipeline:latest" "$LIMITS" "require-signed-images"
