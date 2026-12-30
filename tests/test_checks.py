from osdoctor.checks import (
    check_cluster_operators,
    check_deployments,
    check_nodes,
    check_pods,
    check_pvcs,
    check_services,
    run_all,
    summarize,
)


def _node(name, ready="True", disk="False"):
    return {
        "metadata": {"name": name},
        "status": {
            "conditions": [
                {"type": "Ready", "status": ready},
                {"type": "DiskPressure", "status": disk},
                {"type": "MemoryPressure", "status": "False"},
                {"type": "PIDPressure", "status": "False"},
            ]
        },
    }


def test_nodes_all_ready():
    doc = {"items": [_node("n1"), _node("n2")]}
    findings = check_nodes(doc)
    assert [f.severity for f in findings] == ["OK"]


def test_node_not_ready_fails():
    doc = {"items": [_node("n1", ready="False")]}
    findings = check_nodes(doc)
    assert any(f.severity == "FAIL" and "n1" in f.message for f in findings)


def test_node_disk_pressure_warns():
    doc = {"items": [_node("n1", disk="True")]}
    findings = check_nodes(doc)
    assert any(f.severity == "WARN" and "DiskPressure" in f.message for f in findings)


def _pod(name, phase="Running", restarts=0, waiting=None):
    cs = {"name": "app", "restartCount": restarts, "state": {}}
    if waiting:
        cs["state"] = {"waiting": {"reason": waiting}}
    return {
        "metadata": {"name": name, "namespace": "prod"},
        "status": {"phase": phase, "containerStatuses": [cs]},
    }


def test_pods_healthy():
    doc = {"items": [_pod("a"), _pod("b")]}
    assert [f.severity for f in check_pods(doc)] == ["OK"]


def test_pod_crashloop_fails():
    doc = {"items": [_pod("a", waiting="CrashLoopBackOff")]}
    findings = check_pods(doc)
    assert any(f.severity == "FAIL" for f in findings)


def test_pod_many_restarts_warns():
    doc = {"items": [_pod("a", restarts=9)]}
    findings = check_pods(doc)
    assert any(f.severity == "WARN" and "restarted 9" in f.message for f in findings)


def test_pod_failed_phase_fails():
    doc = {"items": [_pod("a", phase="Failed")]}
    assert any(f.severity == "FAIL" for f in check_pods(doc))


def _op(name, available="True", degraded="False"):
    return {
        "metadata": {"name": name},
        "status": {
            "conditions": [
                {"type": "Available", "status": available},
                {"type": "Degraded", "status": degraded},
            ]
        },
    }


def test_operators_healthy():
    doc = {"items": [_op("etcd"), _op("kube-apiserver")]}
    assert [f.severity for f in check_cluster_operators(doc)] == ["OK"]


def test_operator_degraded_warns():
    doc = {"items": [_op("etcd", degraded="True")]}
    assert any(f.severity == "WARN" for f in check_cluster_operators(doc))


def test_pod_image_pull_fails():
    doc = {"items": [_pod("a", waiting="ImagePullBackOff")]}
    findings = check_pods(doc)
    assert any(
        f.severity == "FAIL" and "cannot pull" in f.message for f in findings
    )


def _deployment(name, desired, available):
    return {
        "metadata": {"name": name, "namespace": "prod"},
        "spec": {"replicas": desired},
        "status": {"availableReplicas": available},
    }


def test_deployments_healthy():
    doc = {"items": [_deployment("web", 3, 3), _deployment("api", 2, 2)]}
    assert [f.severity for f in check_deployments(doc)] == ["OK"]


def test_deployment_zero_available_fails():
    doc = {"items": [_deployment("web", 2, 0)]}
    findings = check_deployments(doc)
    assert any(f.severity == "FAIL" and "0 of 2" in f.message for f in findings)


def test_deployment_partial_warns():
    doc = {"items": [_deployment("web", 3, 1)]}
    findings = check_deployments(doc)
    assert any(f.severity == "WARN" and "1 of 3" in f.message for f in findings)


def test_deployment_scaled_to_zero_skipped():
    doc = {"items": [_deployment("web", 0, 0)]}
    findings = check_deployments(doc)
    assert not any(f.severity == "FAIL" for f in findings)


def test_run_all_and_summary():
    docs = {
        "nodes": {"items": [_node("n1")]},
        "pods": {"items": [_pod("a", waiting="CrashLoopBackOff")]},
        "operators": {"items": [_op("etcd")]},
    }
    findings = run_all(docs)
    counts = summarize(findings)
    assert counts["FAIL"] == 1
    assert counts["OK"] == 2


def _service(name, selector=None, svc_type="ClusterIP"):
    spec = {}
    if selector is not None:
        spec["selector"] = selector
    if svc_type:
        spec["type"] = svc_type
    return {
        "metadata": {"name": name, "namespace": "prod"},
        "spec": spec,
    }


def _endpoints(name, addresses=("10.0.0.1",)):
    subsets = [{"addresses": [{"ip": ip} for ip in addresses]}] if addresses else []
    return {
        "metadata": {"name": name, "namespace": "prod"},
        "subsets": subsets,
    }


def test_services_healthy():
    services = {"items": [_service("web", {"app": "web"})]}
    endpoints = {"items": [_endpoints("web")]}
    assert [f.severity for f in check_services(services, endpoints)] == ["OK"]


def test_service_missing_endpoints_object_fails():
    services = {"items": [_service("web", {"app": "web"})]}
    endpoints = {"items": []}
    findings = check_services(services, endpoints)
    assert any(
        f.severity == "FAIL" and "prod/web" in f.message for f in findings
    )


def test_service_empty_endpoints_fails():
    services = {"items": [_service("web", {"app": "web"})]}
    endpoints = {"items": [_endpoints("web", addresses=())]}
    findings = check_services(services, endpoints)
    assert any(f.severity == "FAIL" and "no endpoints" in f.message for f in findings)


def test_service_external_name_skipped():
    services = {"items": [_service("db", svc_type="ExternalName")]}
    findings = check_services(services, {"items": []})
    assert findings == []


def test_service_without_selector_skipped():
    services = {"items": [_service("manual", selector=None)]}
    findings = check_services(services, {"items": []})
    assert findings == []


def test_services_without_endpoints_data_warns():
    services = {"items": [_service("web", {"app": "web"})]}
    findings = check_services(services)
    assert [f.severity for f in findings] == ["WARN"]
    assert "no endpoints data" in findings[0].message


def test_services_single_object_docs():
    service = _service("web", {"app": "web"})
    service["kind"] = "Service"
    endpoints = _endpoints("web")
    endpoints["kind"] = "Endpoints"
    assert [f.severity for f in check_services(service, endpoints)] == ["OK"]


def test_services_via_run_all():
    docs = {
        "services": {"items": [_service("web", {"app": "web"})]},
        "endpoints": {"items": [_endpoints("web")]},
    }
    findings = run_all(docs)
    assert [f.severity for f in findings] == ["OK"]


def _pvc(name, phase="Bound"):
    pvc = {
        "metadata": {"name": name, "namespace": "prod"},
        "spec": {"storageClassName": "standard", "resources": {"requests": {"storage": "1Gi"}}},
    }
    if phase is not None:
        pvc["status"] = {"phase": phase}
    return pvc


def test_pvcs_healthy():
    doc = {"items": [_pvc("data"), _pvc("logs")]}
    assert [f.severity for f in check_pvcs(doc)] == ["OK"]


def test_pvc_pending_warns():
    doc = {"items": [_pvc("data", "Pending")]}
    findings = check_pvcs(doc)
    assert any(
        f.severity == "WARN" and "prod/data" in f.message for f in findings
    )


def test_pvc_lost_fails():
    doc = {"items": [_pvc("data", "Lost")]}
    findings = check_pvcs(doc)
    assert any(f.severity == "FAIL" and "Lost" in f.message for f in findings)


def test_pvc_without_phase_warns():
    doc = {"items": [_pvc("data", None)]}
    findings = check_pvcs(doc)
    assert any(f.severity == "WARN" for f in findings)


def test_pvcs_empty_input_skipped():
    assert check_pvcs({"items": []}) == []


def test_pvcs_single_object_doc():
    pvc = _pvc("data", "Pending")
    pvc["kind"] = "PersistentVolumeClaim"
    findings = check_pvcs(pvc)
    assert [f.severity for f in findings] == ["WARN"]


def test_pvcs_via_run_all():
    docs = {"pvcs": {"items": [_pvc("data", "Pending"), _pvc("logs")]}}
    findings = run_all(docs)
    assert [f.severity for f in findings] == ["WARN"]


from osdoctor.checks import check_cronjobs, check_jobs


def _job(name, conditions=None, succeeded=0, failed=0, active=0,
         completions=1, suspend=False):
    spec = {"completions": completions}
    if suspend:
        spec["suspend"] = True
    status = {"succeeded": succeeded, "failed": failed, "active": active}
    if conditions:
        status["conditions"] = conditions
    return {
        "metadata": {"name": name, "namespace": "prod"},
        "spec": spec,
        "status": status,
    }


def test_jobs_completed_and_running_healthy():
    doc = {"items": [
        _job("migrate", [{"type": "Complete", "status": "True"}], succeeded=1),
        _job("export", active=1),
    ]}
    assert [f.severity for f in check_jobs(doc)] == ["OK"]


def test_job_failed_condition_fails_with_reason():
    doc = {"items": [_job(
        "export",
        [{"type": "Failed", "status": "True", "reason": "BackoffLimitExceeded"}],
        failed=3,
    )]}
    findings = check_jobs(doc)
    assert any(
        f.severity == "FAIL"
        and "prod/export" in f.message
        and "BackoffLimitExceeded" in f.message
        for f in findings
    )


def test_job_completed_despite_failed_pods_ok():
    doc = {"items": [_job(
        "migrate", [{"type": "Complete", "status": "True"}],
        succeeded=1, failed=2,
    )]}
    assert [f.severity for f in check_jobs(doc)] == ["OK"]


def test_job_failed_pods_not_completed_warns():
    doc = {"items": [_job("export", failed=1, active=1)]}
    findings = check_jobs(doc)
    assert any(
        f.severity == "WARN" and "1 failed pod" in f.message for f in findings
    )


def test_job_stalled_no_active_pods_warns():
    doc = {"items": [_job("export")]}
    findings = check_jobs(doc)
    assert any(
        f.severity == "WARN" and "no active pods" in f.message for f in findings
    )


def test_job_suspended_warns():
    doc = {"items": [_job("export", suspend=True)]}
    findings = check_jobs(doc)
    assert any(
        f.severity == "WARN" and "suspended" in f.message for f in findings
    )


def test_jobs_empty_input_skipped():
    assert check_jobs({"items": []}) == []


def test_jobs_single_object_doc():
    job = _job("export", [{"type": "Failed", "status": "True"}], failed=3)
    job["kind"] = "Job"
    assert [f.severity for f in check_jobs(job)] == ["FAIL"]


def _cronjob(name, schedule="0 2 * * *", suspend=False,
             last_schedule="2026-12-10T02:00:00Z",
             last_success="2026-12-10T02:04:31Z", active=None):
    spec = {"schedule": schedule}
    if suspend:
        spec["suspend"] = True
    status = {}
    if last_schedule:
        status["lastScheduleTime"] = last_schedule
    if last_success:
        status["lastSuccessfulTime"] = last_success
    if active:
        status["active"] = active
    return {
        "metadata": {"name": name, "namespace": "prod"},
        "spec": spec,
        "status": status,
    }


def test_cronjobs_healthy():
    doc = {"items": [_cronjob("backup"), _cronjob("cleanup")]}
    assert [f.severity for f in check_cronjobs(doc)] == ["OK"]


def test_cronjob_suspended_warns():
    doc = {"items": [_cronjob("backup", suspend=True)]}
    findings = check_cronjobs(doc)
    assert any(
        f.severity == "WARN" and "suspended" in f.message for f in findings
    )


def test_cronjob_never_scheduled_warns():
    doc = {"items": [_cronjob("backup", last_schedule=None, last_success=None)]}
    findings = check_cronjobs(doc)
    assert any(
        f.severity == "WARN" and "never been scheduled" in f.message
        for f in findings
    )


def test_cronjob_scheduled_never_succeeded_warns():
    doc = {"items": [_cronjob("backup", last_success=None)]}
    findings = check_cronjobs(doc)
    assert any(
        f.severity == "WARN" and "never succeeded" in f.message
        for f in findings
    )


def test_cronjob_first_run_still_active_ok():
    doc = {"items": [_cronjob(
        "backup", last_success=None, active=[{"name": "backup-123"}],
    )]}
    assert [f.severity for f in check_cronjobs(doc)] == ["OK"]


def test_cronjobs_empty_input_skipped():
    assert check_cronjobs({"items": []}) == []


def test_jobs_and_cronjobs_via_run_all():
    docs = {
        "jobs": {"items": [_job(
            "export", [{"type": "Failed", "status": "True"}], failed=3,
        )]},
        "cronjobs": {"items": [_cronjob("backup", suspend=True)]},
    }
    findings = run_all(docs)
    assert [f.severity for f in findings] == ["FAIL", "WARN"]


from osdoctor.checks import check_node_capacity


def _capacity_node(name, cpu="4", memory="16Gi"):
    return {
        "metadata": {"name": name},
        "status": {"allocatable": {"cpu": cpu, "memory": memory}},
    }


def _scheduled_pod(name, node="worker-1", cpu="500m", memory="1Gi",
                   phase="Running", init_cpu=None):
    spec = {
        "nodeName": node,
        "containers": [{
            "name": "app",
            "resources": {"requests": {"cpu": cpu, "memory": memory}},
        }],
    }
    if init_cpu:
        spec["initContainers"] = [{
            "name": "init",
            "resources": {"requests": {"cpu": init_cpu, "memory": "256Mi"}},
        }]
    return {
        "metadata": {"name": name, "namespace": "prod"},
        "spec": spec,
        "status": {"phase": phase},
    }


def test_capacity_with_headroom_ok():
    nodes = {"items": [_capacity_node("worker-1")]}
    pods = {"items": [_scheduled_pod("a"), _scheduled_pod("b")]}
    assert [f.severity for f in check_node_capacity(nodes, pods)] == ["OK"]


def test_capacity_cpu_nearly_full_warns():
    nodes = {"items": [_capacity_node("worker-1", cpu="4")]}
    pods = {"items": [_scheduled_pod("a", cpu="3800m")]}
    findings = check_node_capacity(nodes, pods)
    assert any(
        f.severity == "WARN" and "worker-1" in f.message and "95%" in f.message
        for f in findings
    )


def test_capacity_memory_overcommitted_fails():
    nodes = {"items": [_capacity_node("worker-1", memory="16Gi")]}
    pods = {"items": [
        _scheduled_pod("a", memory="10Gi"),
        _scheduled_pod("b", memory="8Gi"),
    ]}
    findings = check_node_capacity(nodes, pods)
    assert any(
        f.severity == "FAIL" and "overcommitted on memory" in f.message
        for f in findings
    )


def test_capacity_ignores_terminal_and_unscheduled_pods():
    nodes = {"items": [_capacity_node("worker-1", cpu="4")]}
    done = _scheduled_pod("done", cpu="4", phase="Succeeded")
    pending = _scheduled_pod("pending", cpu="4", phase="Pending")
    del pending["spec"]["nodeName"]
    pods = {"items": [done, pending]}
    assert [f.severity for f in check_node_capacity(nodes, pods)] == ["OK"]


def test_capacity_init_container_counts_at_its_peak():
    # App containers ask for 1 core, but the init container peaks at
    # 3.8 cores — that peak is what the scheduler reserves.
    nodes = {"items": [_capacity_node("worker-1", cpu="4")]}
    pods = {"items": [_scheduled_pod("a", cpu="1", init_cpu="3800m")]}
    findings = check_node_capacity(nodes, pods)
    assert any(f.severity == "WARN" and "95%" in f.message for f in findings)


def test_capacity_without_pods_data_warns():
    nodes = {"items": [_capacity_node("worker-1")]}
    findings = check_node_capacity(nodes)
    assert [f.severity for f in findings] == ["WARN"]
    assert "no pods data" in findings[0].message


def test_capacity_node_without_allocatable_skipped():
    nodes = {"items": [{"metadata": {"name": "worker-1"}, "status": {}}]}
    pods = {"items": [_scheduled_pod("a", cpu="99")]}
    assert check_node_capacity(nodes, pods) == []


def test_capacity_via_run_all():
    node = _capacity_node("worker-1", cpu="4")
    node["status"]["conditions"] = [{"type": "Ready", "status": "True"}]
    docs = {
        "nodes": {"items": [node]},
        "pods": {"items": [_scheduled_pod("a", cpu="3800m")]},
    }
    findings = run_all(docs)
    assert any(
        f.check == "capacity" and f.severity == "WARN" for f in findings
    )


from osdoctor.checks import check_routes


def _route(name, host=None, ingress="admitted"):
    spec = {"to": {"kind": "Service", "name": name}}
    if host:
        spec["host"] = host
    route = {
        "metadata": {"name": name, "namespace": "prod"},
        "spec": spec,
        "status": {},
    }
    if ingress == "admitted":
        route["status"]["ingress"] = [{
            "host": host or f"{name}-prod.apps.example.com",
            "routerName": "default",
            "conditions": [{"type": "Admitted", "status": "True"}],
        }]
    elif ingress == "rejected":
        route["status"]["ingress"] = [{
            "host": host or f"{name}-prod.apps.example.com",
            "routerName": "default",
            "conditions": [{
                "type": "Admitted",
                "status": "False",
                "reason": "HostAlreadyClaimed",
            }],
        }]
    elif ingress == "pending":
        route["status"]["ingress"] = [{
            "host": host or f"{name}-prod.apps.example.com",
            "routerName": "default",
            "conditions": [],
        }]
    # ingress == "none" leaves status without any ingress entries.
    return route


def test_routes_admitted_healthy():
    doc = {"items": [_route("web"), _route("api")]}
    assert [f.severity for f in check_routes(doc)] == ["OK"]


def test_route_rejected_fails_with_reason():
    doc = {"items": [_route("web", host="www.example.com", ingress="rejected")]}
    findings = check_routes(doc)
    assert any(
        f.severity == "FAIL"
        and "prod/web" in f.message
        and "www.example.com" in f.message
        and "HostAlreadyClaimed" in f.message
        for f in findings
    )


def test_route_admitted_on_one_router_ok():
    # Rejected by one router but admitted by another: reachable
    # through the router that admitted it, so no finding.
    route = _route("web", ingress="rejected")
    route["status"]["ingress"].append({
        "host": "web-prod.apps.example.com",
        "routerName": "internal",
        "conditions": [{"type": "Admitted", "status": "True"}],
    })
    assert [f.severity for f in check_routes({"items": [route]})] == ["OK"]


def test_route_without_ingress_warns():
    doc = {"items": [_route("web", ingress="none")]}
    findings = check_routes(doc)
    assert any(
        f.severity == "WARN" and "not been admitted" in f.message
        for f in findings
    )


def test_route_ingress_without_admitted_condition_warns():
    doc = {"items": [_route("web", ingress="pending")]}
    assert [f.severity for f in check_routes(doc)] == ["WARN"]


def test_routes_empty_input_skipped():
    assert check_routes({"items": []}) == []


def test_routes_single_object_doc():
    route = _route("web", ingress="rejected")
    route["kind"] = "Route"
    assert [f.severity for f in check_routes(route)] == ["FAIL"]


def test_routes_via_run_all():
    docs = {"routes": {"items": [_route("web", ingress="rejected")]}}
    findings = run_all(docs)
    assert [(f.check, f.severity) for f in findings] == [("routes", "FAIL")]


from osdoctor.checks import check_daemonsets


def _daemonset(name="log-agent", desired=3, ready=3, updated=3,
               misscheduled=0, strategy="RollingUpdate"):
    return {
        "metadata": {"name": name, "namespace": "prod"},
        "spec": {"updateStrategy": {"type": strategy}},
        "status": {
            "desiredNumberScheduled": desired,
            "currentNumberScheduled": desired,
            "numberReady": ready,
            "numberAvailable": ready,
            "numberUnavailable": desired - ready,
            "updatedNumberScheduled": updated,
            "numberMisscheduled": misscheduled,
        },
    }


def test_daemonsets_all_ready_healthy():
    doc = {"items": [_daemonset(), _daemonset("node-exporter")]}
    assert [f.severity for f in check_daemonsets(doc)] == ["OK"]


def test_daemonset_none_ready_fails():
    doc = {"items": [_daemonset(ready=0, updated=0)]}
    findings = check_daemonsets(doc)
    assert any(
        f.severity == "FAIL" and "prod/log-agent" in f.message
        and "0 of 3" in f.message
        for f in findings
    )


def test_daemonset_some_ready_warns():
    doc = {"items": [_daemonset(ready=2)]}
    findings = check_daemonsets(doc)
    assert [f.severity for f in findings] == ["WARN"]
    assert "2 of 3" in findings[0].message


def test_daemonset_desired_on_zero_nodes_warns():
    doc = {"items": [_daemonset(desired=0, ready=0, updated=0)]}
    findings = check_daemonsets(doc)
    assert [f.severity for f in findings] == ["WARN"]
    assert "0 nodes" in findings[0].message


def test_daemonset_misscheduled_warns():
    doc = {"items": [_daemonset(misscheduled=1)]}
    findings = check_daemonsets(doc)
    assert [f.severity for f in findings] == ["WARN"]
    assert "misscheduled" in findings[0].message


def test_daemonset_rollout_not_finished_warns():
    doc = {"items": [_daemonset(updated=1)]}
    findings = check_daemonsets(doc)
    assert [f.severity for f in findings] == ["WARN"]
    assert "rollout has not finished" in findings[0].message


def test_daemonset_ondelete_rollout_not_flagged():
    # OnDelete pods update only when deleted by hand, so an updated
    # count behind the desired count is expected, not a stuck rollout.
    doc = {"items": [_daemonset(updated=1, strategy="OnDelete")]}
    assert [f.severity for f in check_daemonsets(doc)] == ["OK"]


def test_daemonsets_empty_input_skipped():
    assert check_daemonsets({"items": []}) == []


def test_daemonsets_single_object_doc():
    ds = _daemonset(ready=0, updated=0)
    ds["kind"] = "DaemonSet"
    assert [f.severity for f in check_daemonsets(ds)] == ["FAIL"]


def test_daemonsets_via_run_all():
    docs = {"daemonsets": {"items": [_daemonset(ready=2)]}}
    findings = run_all(docs)
    assert [(f.check, f.severity) for f in findings] == [
        ("daemonsets", "WARN")
    ]
