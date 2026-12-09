package main

import rego.v1

# Pod spec of the workload kinds we deploy.
pod_spec := input.spec.template.spec if input.kind == "Deployment"

pod_spec := input.spec if input.kind == "Pod"

deny contains msg if {
	object.get(pod_spec, ["securityContext", "runAsNonRoot"], false) != true
	msg := sprintf("%s/%s: pod must set securityContext.runAsNonRoot: true", [input.kind, input.metadata.name])
}

deny contains msg if {
	object.get(pod_spec, ["securityContext", "seccompProfile", "type"], "") != "RuntimeDefault"
	msg := sprintf("%s/%s: pod must set seccompProfile.type: RuntimeDefault", [input.kind, input.metadata.name])
}

deny contains msg if {
	object.get(pod_spec, "automountServiceAccountToken", true) != false
	msg := sprintf("%s/%s: pod must set automountServiceAccountToken: false", [input.kind, input.metadata.name])
}

deny contains msg if {
	some c in pod_spec.containers
	object.get(c, ["securityContext", "readOnlyRootFilesystem"], false) != true
	msg := sprintf("container %q must set readOnlyRootFilesystem: true", [c.name])
}

deny contains msg if {
	some c in pod_spec.containers
	object.get(c, ["securityContext", "allowPrivilegeEscalation"], true) != false
	msg := sprintf("container %q must set allowPrivilegeEscalation: false", [c.name])
}

deny contains msg if {
	some c in pod_spec.containers
	not "ALL" in object.get(c, ["securityContext", "capabilities", "drop"], [])
	msg := sprintf("container %q must drop ALL capabilities", [c.name])
}

deny contains msg if {
	some c in pod_spec.containers
	object.get(c, ["securityContext", "privileged"], false) == true
	msg := sprintf("container %q must not be privileged", [c.name])
}

deny contains msg if {
	some c in pod_spec.containers
	not regex.match(`@sha256:[a-f0-9]{64}$`, c.image)
	msg := sprintf("container %q image must be pinned by sha256 digest, got %q", [c.name, c.image])
}

deny contains msg if {
	some c in pod_spec.containers
	some r in ["cpu", "memory"]
	object.get(c, ["resources", "limits", r], "") == ""
	msg := sprintf("container %q must set resources.limits.%s", [c.name, r])
}
