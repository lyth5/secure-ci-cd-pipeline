package main

import rego.v1

block := "0000000000000000"

image := sprintf("ghcr.io/lyth5/secure-ci-cd-pipeline@sha256:%s", [concat("", [block, block, block, block])])

good := {
	"kind": "Deployment",
	"metadata": {"name": "demo"},
	"spec": {"template": {"spec": {
		"automountServiceAccountToken": false,
		"securityContext": {"runAsNonRoot": true, "seccompProfile": {"type": "RuntimeDefault"}},
		"containers": [{
			"name": "app",
			"image": image,
			"securityContext": {
				"allowPrivilegeEscalation": false,
				"readOnlyRootFilesystem": true,
				"capabilities": {"drop": ["ALL"]},
			},
			"resources": {"limits": {"cpu": "250m", "memory": "128Mi"}},
		}],
	}}},
}

patched(ops) := json.patch(good, ops)

test_good_deployment_passes if {
	count(deny) == 0 with input as good
}

test_non_workload_kind_ignored if {
	count(deny) == 0 with input as {"kind": "Service", "metadata": {"name": "x"}}
}

test_tag_instead_of_digest_denied if {
	bad := patched([{"op": "replace", "path": "/spec/template/spec/containers/0/image", "value": "ghcr.io/lyth5/secure-ci-cd-pipeline:latest"}])
	some msg in deny with input as bad
	contains(msg, "digest")
}

test_privilege_escalation_denied if {
	bad := patched([{"op": "replace", "path": "/spec/template/spec/containers/0/securityContext/allowPrivilegeEscalation", "value": true}])
	some msg in deny with input as bad
	contains(msg, "allowPrivilegeEscalation")
}

test_missing_limits_denied if {
	bad := patched([{"op": "remove", "path": "/spec/template/spec/containers/0/resources"}])
	some msg in deny with input as bad
	contains(msg, "resources.limits")
}

test_root_pod_denied if {
	bad := patched([{"op": "replace", "path": "/spec/template/spec/securityContext/runAsNonRoot", "value": false}])
	some msg in deny with input as bad
	contains(msg, "runAsNonRoot")
}
