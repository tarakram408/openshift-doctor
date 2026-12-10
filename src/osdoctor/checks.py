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


def _as_list(doc, kind):
    """Accept a List document, or a single object of the given kind."""
    if isinstance(doc, dict) and doc.get("kind") == kind:
        return [doc]
    return _items(doc)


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


def _endpoint_addresses(endpoints_doc):
    """Map (namespace, name) -> True where the Endpoints object lists
    at least one address (a pod ready to receive traffic)."""
    live = {}
    for ep in _as_list(endpoints_doc, "Endpoints"):
        meta = ep.get("metadata", {})
        key = (meta.get("namespace", "?"), meta.get("name", "?"))
        addresses = []
        for subset in ep.get("subsets", []) or []:
            addresses += subset.get("addresses", []) or []
        live[key] = bool(addresses)
    return live


def check_services(services_doc, endpoints_doc=None):
    """A Service is only useful if traffic can reach a pod behind it.

    Flags Services whose selector matches no ready endpoint: either no
    Endpoints object exists for the Service, or its Endpoints list no
    addresses. ExternalName Services and Services without a selector
    (their Endpoints are managed by hand) are skipped — there is nothing
    to match against. Without endpoints data the check cannot run, so it
    says so instead of guessing.
    """
    findings = []
    services = _as_list(services_doc, "Service")
    if not services:
        return findings
    if endpoints_doc is None:
        return [
            Finding(
                "WARN",
                "services",
                "Services supplied but no endpoints data — pass "
                "--endpoints (from `oc get endpoints -A -o yaml`) to "
                "check them.",
            )
        ]
    live = _endpoint_addresses(endpoints_doc)
    checked = 0
    for svc in services:
        meta = svc.get("metadata", {})
        name = f"{meta.get('namespace', '?')}/{meta.get('name', '?')}"
        spec = svc.get("spec", {}) or {}
        if spec.get("type") == "ExternalName":
            continue  # ExternalName Services never have Endpoints.
        if not spec.get("selector"):
            continue  # Endpoints managed by hand; nothing to match.
        checked += 1
        key = (meta.get("namespace", "?"), meta.get("name", "?"))
        if not live.get(key):
            findings.append(
                Finding(
                    "FAIL",
                    "services",
                    f"Service {name} has no endpoints — no pods are "
                    "receiving its traffic. Check that its selector "
                    "matches a running pod's labels.",
                )
            )
    if not findings and checked:
        findings.append(
            Finding(
                "OK",
                "services",
                f"All {checked} service(s) with selectors have endpoints.",
            )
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


def check_pvcs(pvcs_doc):
    """PersistentVolumeClaims should all be Bound to a volume.

    A Pending claim means no storage has been provisioned for it yet,
    so any pod that mounts it cannot start. A Lost claim means its
    volume is gone. Claims with no phase reported yet are flagged as
    well — a claim fresh out of `oc create` may briefly have none, but
    one stuck that way is worth a look.
    """
    findings = []
    pvcs = _as_list(pvcs_doc, "PersistentVolumeClaim")
    if not pvcs:
        return findings
    for pvc in pvcs:
        meta = pvc.get("metadata", {})
        name = f"{meta.get('namespace', '?')}/{meta.get('name', '?')}"
        phase = pvc.get("status", {}).get("phase")
        if phase == "Bound":
            continue
        if phase == "Pending":
            findings.append(
                Finding(
                    "WARN",
                    "pvcs",
                    f"PVC {name} is Pending — not bound to any storage "
                    "yet. Pods mounting it cannot start; check the "
                    "StorageClass and whether the provisioner can "
                    "supply a volume.",
                )
            )
        elif phase == "Lost":
            findings.append(
                Finding(
                    "FAIL",
                    "pvcs",
                    f"PVC {name} is Lost — its volume is gone. Data on "
                    "it is not recoverable from the claim; restore "
                    "from backup if one exists.",
                )
            )
        else:
            findings.append(
                Finding(
                    "WARN",
                    "pvcs",
                    f"PVC {name} has no usable phase "
                    f"({phase!r} reported) — check whether its "
                    "StorageClass can provision a volume.",
                )
            )
    if not findings:
        findings.append(
            Finding(
                "OK",
                "pvcs",
                f"All {len(pvcs)} persistent volume claim(s) Bound.",
            )
        )
    return findings


def check_jobs(jobs_doc):
    """Jobs should complete; a failed or stalled Job needs a human.

    A Job whose Failed condition is True has given up (usually after
    exhausting its backoff limit) and fails the check. Failed pods on a
    Job that has not completed yet warn — it may still recover, but
    someone should look at the pod logs. A Job with no active pods that
    has not reached its completion count warns too: nothing is running
    it and nothing will finish it. Suspended Jobs warn rather than
    fail, since suspending is sometimes deliberate. A completed Job is
    healthy even if some of its pods failed along the way.
    """
    findings = []
    jobs = _as_list(jobs_doc, "Job")
    if not jobs:
        return findings
    for job in jobs:
        meta = job.get("metadata", {})
        name = f"{meta.get('namespace', '?')}/{meta.get('name', '?')}"
        spec = job.get("spec", {}) or {}
        status = job.get("status", {}) or {}
        conditions = {
            c.get("type"): c for c in status.get("conditions", []) or []
        }
        failed_cond = conditions.get("Failed", {})
        if failed_cond.get("status") == "True":
            detail = failed_cond.get("reason") or failed_cond.get("message")
            suffix = f" ({detail})" if detail else ""
            findings.append(
                Finding(
                    "FAIL",
                    "jobs",
                    f"Job {name} has failed{suffix}. Check its pod "
                    "logs; it will not retry on its own.",
                )
            )
            continue
        if conditions.get("Complete", {}).get("status") == "True":
            continue
        if spec.get("suspend"):
            findings.append(
                Finding(
                    "WARN",
                    "jobs",
                    f"Job {name} is suspended — it will not run until "
                    "someone unsuspends it.",
                )
            )
            continue
        failed_pods = status.get("failed", 0) or 0
        if failed_pods:
            findings.append(
                Finding(
                    "WARN",
                    "jobs",
                    f"Job {name} has {failed_pods} failed pod(s) and "
                    "has not completed yet. Check the pod logs before "
                    "it exhausts its backoff limit.",
                )
            )
            continue
        completions = spec.get("completions", 1) or 1
        succeeded = status.get("succeeded", 0) or 0
        active = status.get("active", 0) or 0
        if succeeded < completions and not active:
            findings.append(
                Finding(
                    "WARN",
                    "jobs",
                    f"Job {name} has not completed ({succeeded} of "
                    f"{completions} completion(s)) and has no active "
                    "pods — nothing is running it. Check for scheduling "
                    "or image-pull problems on its pods.",
                )
            )
    if not findings:
        findings.append(
            Finding("OK", "jobs", f"All {len(jobs)} job(s) completed or running.")
        )
    return findings


def check_cronjobs(cronjobs_doc):
    """CronJobs should be scheduling and succeeding on schedule.

    A suspended CronJob will never run until unsuspended. One with no
    lastScheduleTime has never fired — fine for a brand-new CronJob,
    a problem for one older than its schedule. One that has been
    scheduled but has no lastSuccessfulTime and no job currently
    running has only ever failed.
    """
    findings = []
    cronjobs = _as_list(cronjobs_doc, "CronJob")
    if not cronjobs:
        return findings
    for cronjob in cronjobs:
        meta = cronjob.get("metadata", {})
        name = f"{meta.get('namespace', '?')}/{meta.get('name', '?')}"
        spec = cronjob.get("spec", {}) or {}
        status = cronjob.get("status", {}) or {}
        if spec.get("suspend"):
            findings.append(
                Finding(
                    "WARN",
                    "cronjobs",
                    f"CronJob {name} is suspended — it will not run on "
                    f"its schedule ({spec.get('schedule', '?')}) until "
                    "someone unsuspends it.",
                )
            )
            continue
        if not status.get("lastScheduleTime"):
            findings.append(
                Finding(
                    "WARN",
                    "cronjobs",
                    f"CronJob {name} has never been scheduled yet. If "
                    "it is older than its schedule "
                    f"({spec.get('schedule', '?')}), check why it is "
                    "not firing.",
                )
            )
            continue
        if not status.get("lastSuccessfulTime") and not status.get("active"):
            findings.append(
                Finding(
                    "WARN",
                    "cronjobs",
                    f"CronJob {name} has been scheduled but has never "
                    "succeeded. Check the logs of its most recent job.",
                )
            )
    if not findings:
        findings.append(
            Finding(
                "OK",
                "cronjobs",
                f"All {len(cronjobs)} cronjob(s) scheduling and succeeding.",
            )
        )
    return findings


def run_all(docs):
    """docs: dict with optional keys 'nodes', 'pods', 'operators',
    'deployments', 'services', 'endpoints', 'pvcs', 'jobs', 'cronjobs'."""
    findings = []
    if "nodes" in docs:
        findings += check_nodes(docs["nodes"])
    if "pods" in docs:
        findings += check_pods(docs["pods"])
    if "operators" in docs:
        findings += check_cluster_operators(docs["operators"])
    if "deployments" in docs:
        findings += check_deployments(docs["deployments"])
    if "services" in docs:
        findings += check_services(docs["services"], docs.get("endpoints"))
    if "pvcs" in docs:
        findings += check_pvcs(docs["pvcs"])
    if "jobs" in docs:
        findings += check_jobs(docs["jobs"])
    if "cronjobs" in docs:
        findings += check_cronjobs(docs["cronjobs"])
    return findings


def summarize(findings):
    counts = {"OK": 0, "WARN": 0, "FAIL": 0}
    for f in findings:
        counts[f.severity] = counts.get(f.severity, 0) + 1
    return counts
