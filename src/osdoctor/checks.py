"""Health checks that run on parsed `oc get ... -o yaml` documents.

Each check takes plain Python data (already parsed from YAML/JSON) and
returns a list of Finding objects. No cluster access happens here, which
keeps every check unit-testable offline.
"""

from dataclasses import dataclass


@dataclass
class Finding:
    severity: str  # "OK", "WARN", or "FAIL"
    check: str
    message: str


def _items(doc):
    if isinstance(doc, dict):
        return doc.get("items", []) or []
    return []


def check_nodes(nodes_doc):
    """Nodes should all be Ready, and none should be under pressure."""
    findings = []
    nodes = _items(nodes_doc)
    if not nodes:
        return [Finding("WARN", "nodes", "No nodes found in the input.")]
    for node in nodes:
        name = node.get("metadata", {}).get("name", "<unknown>")
        conditions = {
            c.get("type"): c.get("status")
            for c in node.get("status", {}).get("conditions", [])
        }
        if conditions.get("Ready") != "True":
            findings.append(
                Finding("FAIL", "nodes", f"Node {name} is not Ready.")
            )
        for pressure in ("DiskPressure", "MemoryPressure", "PIDPressure"):
            if conditions.get(pressure) == "True":
                findings.append(
                    Finding("WARN", "nodes", f"Node {name} reports {pressure}.")
                )
    if not findings:
        findings.append(
            Finding("OK", "nodes", f"All {len(nodes)} node(s) Ready, no pressure.")
        )
    return findings


def check_pods(pods_doc):
    """Flag pods that are not Running/Succeeded, or are restart-looping."""
    findings = []
    pods = _items(pods_doc)
    bad_phases = {"Failed", "Unknown"}
    for pod in pods:
        meta = pod.get("metadata", {})
        name = f"{meta.get('namespace', '?')}/{meta.get('name', '?')}"
        phase = pod.get("status", {}).get("phase", "Unknown")
        if phase in bad_phases:
            findings.append(
                Finding("FAIL", "pods", f"Pod {name} is in phase {phase}.")
            )
        elif phase not in ("Running", "Succeeded"):
            findings.append(
                Finding("WARN", "pods", f"Pod {name} is {phase}, not Running.")
            )
        for cs in pod.get("status", {}).get("containerStatuses", []) or []:
            restarts = cs.get("restartCount", 0)
            waiting = (cs.get("state", {}).get("waiting") or {}).get("reason", "")
            if waiting == "CrashLoopBackOff":
                findings.append(
                    Finding(
                        "FAIL",
                        "pods",
                        f"Pod {name} container {cs.get('name')} is in CrashLoopBackOff.",
                    )
                )
            elif waiting in ("ImagePullBackOff", "ErrImagePull"):
                findings.append(
                    Finding(
                        "FAIL",
                        "pods",
                        f"Pod {name} container {cs.get('name')} cannot pull its "
                        f"image ({waiting}) — check the image name and registry access.",
                    )
                )
            elif restarts >= 5:
                findings.append(
                    Finding(
                        "WARN",
                        "pods",
                        f"Pod {name} container {cs.get('name')} restarted {restarts} times.",
                    )
                )
    if not findings:
        findings.append(
            Finding("OK", "pods", f"All {len(pods)} pod(s) look healthy.")
        )
    return findings


def check_cluster_operators(operators_doc):
    """OpenShift ClusterOperators should be Available and not Degraded."""
    findings = []
    ops = _items(operators_doc)
    if not ops:
        return findings  # Not an OpenShift cluster (or no data): skip quietly.
    for op in ops:
        name = op.get("metadata", {}).get("name", "<unknown>")
        conditions = {
            c.get("type"): c.get("status")
            for c in op.get("status", {}).get("conditions", [])
        }
        if conditions.get("Available") != "True":
            findings.append(
                Finding("FAIL", "operators", f"Operator {name} is not Available.")
            )
        if conditions.get("Degraded") == "True":
            findings.append(
                Finding("WARN", "operators", f"Operator {name} is Degraded.")
            )
    if not findings:
        findings.append(
            Finding("OK", "operators", f"All {len(ops)} cluster operator(s) healthy.")
        )
    return findings


def check_deployments(deployments_doc):
    """Deployments should have all desired replicas available."""
    findings = []
    deployments = _items(deployments_doc)
    if not deployments:
        return findings
    for dep in deployments:
        meta = dep.get("metadata", {})
        name = f"{meta.get('namespace', '?')}/{meta.get('name', '?')}"
        desired = dep.get("spec", {}).get("replicas", 1)
        available = dep.get("status", {}).get("availableReplicas", 0)
        if desired == 0:
            continue  # Scaled to zero on purpose.
        if available == 0:
            findings.append(
                Finding(
                    "FAIL",
                    "deployments",
                    f"Deployment {name} has 0 of {desired} replica(s) available.",
                )
            )
        elif available < desired:
            findings.append(
                Finding(
                    "WARN",
                    "deployments",
                    f"Deployment {name} has {available} of {desired} replica(s) available.",
                )
            )
    if not findings:
        findings.append(
            Finding(
                "OK",
                "deployments",
                f"All {len(deployments)} deployment(s) fully available.",
            )
        )
    return findings


def run_all(docs):
    """docs: dict with optional keys 'nodes', 'pods', 'operators', 'deployments'."""
    findings = []
    if "nodes" in docs:
        findings += check_nodes(docs["nodes"])
    if "pods" in docs:
        findings += check_pods(docs["pods"])
    if "operators" in docs:
        findings += check_cluster_operators(docs["operators"])
    if "deployments" in docs:
        findings += check_deployments(docs["deployments"])
    return findings


def summarize(findings):
    counts = {"OK": 0, "WARN": 0, "FAIL": 0}
    for f in findings:
        counts[f.severity] = counts.get(f.severity, 0) + 1
    return counts
