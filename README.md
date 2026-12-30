# openshift-doctor

Plain-English health checks for OpenShift and Kubernetes clusters.

`osdoctor` reads the same YAML you would get from `oc get ... -o yaml` and
turns it into a short report a human can act on: which node is not Ready,
which pod is stuck in CrashLoopBackOff, which cluster operator is Degraded —
each as an `OK` / `WARN` / `FAIL` line, with a summary at the end. It exits
with code 1 when anything FAILs, so it can also gate a script or CI job.

## Install

```bash
pip install openshift-doctor
```

Or from source:

```bash
git clone https://github.com/tarakram408/openshift-doctor.git
cd openshift-doctor
pip install .
```

## Use

Against files you saved (works offline, no cluster needed):

```bash
oc get nodes -o yaml > nodes.yaml
oc get pods -A -o yaml > pods.yaml
oc get clusteroperators -o yaml > co.yaml
oc get deployments -A -o yaml > deployments.yaml
oc get services -A -o yaml > services.yaml
oc get endpoints -A -o yaml > endpoints.yaml
oc get pvc -A -o yaml > pvcs.yaml
oc get jobs -A -o yaml > jobs.yaml
oc get cronjobs -A -o yaml > cronjobs.yaml
oc get routes -A -o yaml > routes.yaml
oc get daemonsets -A -o yaml > daemonsets.yaml

osdoctor --nodes nodes.yaml --pods pods.yaml --operators co.yaml \
  --deployments deployments.yaml \
  --services services.yaml --endpoints endpoints.yaml \
  --pvcs pvcs.yaml --jobs jobs.yaml --cronjobs cronjobs.yaml \
  --routes routes.yaml --daemonsets daemonsets.yaml
```

Against a live cluster (`oc` must be installed and logged in):

```bash
osdoctor --live
```

Try it on the bundled samples:

```bash
osdoctor --nodes examples/sample-nodes.yaml --pods examples/sample-pods.yaml
```

```
[WARN] (nodes) Node worker-1 reports DiskPressure.
[FAIL] (pods) Pod prod/api-5c4b1 container api is in CrashLoopBackOff.

Summary: 0 OK, 1 warning(s), 1 failure(s).
```

The cluster-operator check (OpenShift only) needs its own file:

```bash
osdoctor --operators examples/sample-operators.yaml
```

```
[WARN] (operators) Operator ingress is Degraded.
[FAIL] (operators) Operator monitoring is not Available.

Summary: 0 OK, 1 warning(s), 1 failure(s).
```

An operator that is Available but Degraded warns — it is still
serving, but something is wrong underneath. One that is not
Available fails. On plain Kubernetes there are no cluster
operators, so this check is skipped quietly.

The deployments check needs its own file:

```bash
osdoctor --deployments examples/sample-deployments.yaml
```

```
[FAIL] (deployments) Deployment prod/billing has 0 of 2 replica(s) available.

Summary: 0 OK, 0 warning(s), 1 failure(s).
```

Zero available replicas fails; some but not all available warns,
and a deployment deliberately scaled to zero is skipped.

The services check needs its own pair of files:

```bash
osdoctor --services examples/sample-services.yaml --endpoints examples/sample-endpoints.yaml
```

```
[FAIL] (services) Service prod/api has no endpoints — no pods are receiving its traffic. Check that its selector matches a running pod's labels.

Summary: 0 OK, 0 warning(s), 1 failure(s).
```

The PVC check needs its own file:

```bash
osdoctor --pvcs examples/sample-pvcs.yaml
```

```
[WARN] (pvcs) PVC prod/uploads is Pending — not bound to any storage yet. Pods mounting it cannot start; check the StorageClass and whether the provisioner can supply a volume.

Summary: 0 OK, 1 warning(s), 0 failure(s).
```

The Jobs and CronJobs checks need their own files:

```bash
osdoctor --jobs examples/sample-jobs.yaml --cronjobs examples/sample-cronjobs.yaml
```

```
[FAIL] (jobs) Job prod/report-export has failed (BackoffLimitExceeded). Check its pod logs; it will not retry on its own.
[WARN] (cronjobs) CronJob prod/weekly-cleanup is suspended — it will not run on its schedule (0 3 * * 0) until someone unsuspends it.

Summary: 0 OK, 1 warning(s), 1 failure(s).
```

The routes check (OpenShift only) needs its own file:

```bash
osdoctor --routes examples/sample-routes.yaml
```

```
[FAIL] (routes) Route prod/shop (shop.example.com) was not admitted by any router (HostAlreadyClaimed) — its hostname will not serve this application. If the host is already claimed, another route owns it; rename this route's host or remove the conflicting route.
[WARN] (routes) Route prod/reports (reports-prod.apps.example.com) has not been admitted by any router yet. That is normal for a few seconds after creation; if it stays this way, check that a router is running and can see this namespace.

Summary: 0 OK, 1 warning(s), 1 failure(s).
```

A route only receives traffic once a router admits it. Rejected by
every router (often `HostAlreadyClaimed` — another route owns the
hostname) fails; not picked up by any router yet warns. Admission
on any one router is enough.

The DaemonSets check needs its own file:

```bash
osdoctor --daemonsets examples/sample-daemonsets.yaml
```

```
[WARN] (daemonsets) DaemonSet prod/log-agent has 2 of 3 pod(s) ready — some targeted nodes are not running it yet. Check its pods on those nodes.

Summary: 0 OK, 1 warning(s), 0 failure(s).
```

A DaemonSet usually runs a node agent, so a pod missing or not
ready on some nodes means those nodes are silently uncovered.
Ready on none of the desired nodes fails; ready on only some
warns, as do misscheduled pods, a DaemonSet scheduled on zero
nodes, and a RollingUpdate rollout that has not finished
(OnDelete DaemonSets are exempt — their pods update only when
deleted by hand).

The node-capacity check runs automatically whenever both `--nodes` and
`--pods` are supplied (including `--live`):

```bash
osdoctor --nodes examples/sample-capacity-nodes.yaml --pods examples/sample-capacity-pods.yaml
```

```
[OK] (nodes) All 1 node(s) Ready, no pressure.
[OK] (pods) All 2 pod(s) look healthy.
[WARN] (capacity) Node worker-1 has almost no CPU headroom: pods request 3.80 cores of 4.00 cores allocatable (95%). New pods may not schedule here.
[FAIL] (capacity) Node worker-1 is overcommitted on memory: pods request 18.0 Gi of 16.0 Gi allocatable (112%). Lower some requests or add capacity before pods start failing to schedule.

Summary: 2 OK, 1 warning(s), 1 failure(s).
```

## What it checks

- **Nodes** — Ready status, plus Disk / Memory / PID pressure.
- **Pods** — phase (Failed/Unknown fail, anything not Running warns),
  CrashLoopBackOff, image-pull failures (ImagePullBackOff / ErrImagePull),
  and containers restarting 5+ times.
- **Cluster operators** (OpenShift) — Available and Degraded conditions.
- **Deployments** — available replicas vs. desired (FAIL at zero available,
  WARN when only some are up).
- **Services** — a Service whose selector matches no ready endpoint
  (no Endpoints object, or one with no addresses) fails — its traffic
  has nowhere to go. Needs `--endpoints` alongside `--services`.
  ExternalName Services and Services without a selector are skipped.
- **PersistentVolumeClaims** — a claim that is not Bound: Pending warns
  (no storage provisioned yet, so pods mounting it cannot start),
  Lost fails (its volume is gone). Needs `--pvcs`.
- **Jobs** — a Job whose Failed condition is True fails (it gave up,
  usually at its backoff limit); failed pods on an unfinished Job,
  a stalled Job with no active pods, and a suspended Job warn.
  Needs `--jobs`.
- **CronJobs** — a suspended CronJob, one that has never been
  scheduled, and one that has been scheduled but never succeeded
  warn. Needs `--cronjobs`.
- **Routes** (OpenShift) — a route no router admitted: rejected by
  every router (e.g. `HostAlreadyClaimed`) fails, since its hostname
  will not serve the application; not yet picked up by any router
  warns. Admission on any one router is enough. Needs `--routes`.
- **DaemonSets** — a node agent not ready on every targeted node:
  ready on none fails, ready on only some warns, as do misscheduled
  pods, a DaemonSet scheduled on zero nodes, and an unfinished
  RollingUpdate rollout. Needs `--daemonsets`.
- **Node capacity** — the CPU/memory *requests* of the pods scheduled
  on each node vs. the node's allocatable CPU/memory: 90%+ promised
  warns (almost no room for new pods), over 100% fails
  (overcommitted). Init containers count at their peak, finished and
  unscheduled pods reserve nothing. Runs when both `--nodes` and
  `--pods` are supplied.

## Troubleshooting

**Exit codes.** `0` means no FAILs (warnings may still be present),
`1` means at least one FAIL was found, and `2` means the input itself
could not be read — so a script can tell "the cluster is unhealthy"
apart from "the check never ran".

**"could not parse … file: it is not valid YAML".** The file is
truncated, or it captured an `oc` error message instead of YAML (for
example, `oc get pods -A -o yaml > pods.yaml` run while logged out).
The error names the line and column; regenerate the file with the
command it prints.

**"does not look like `oc get -o yaml` output".** Plain table output
(`oc get nodes` without `-o yaml`) cannot be checked. Re-save with
`-o yaml`; a single object (`oc get node worker-0 -o yaml`) works too,
not just the `List` form.

**"is empty".** The saved file has nothing in it — usually the `oc`
command failed before writing. Regenerate it and check `oc` itself
succeeded.

**A check did not run.** Checks only run on the data you pass: the
services check needs `--endpoints` alongside `--services`, and the
node-capacity check needs both `--nodes` and `--pods`. Passing one
half of a pair warns instead of guessing. In `--live` mode everything
is fetched for you, but a kind that cannot be fetched (for example,
cluster operators on plain Kubernetes) is reported as a warning and
skipped.

**File mode or `--live`?** File mode works offline and on a snapshot
someone else captured — handy for a support bundle or a cluster you
cannot reach. `--live` is the same checks against the cluster `oc` is
currently logged in to, with nothing to save first.

## Development

```bash
pip install -e .
python -m pytest tests/
```

The checks themselves are pure functions over parsed YAML, so every rule is
unit-tested offline in `tests/`. Contributions welcome — new
checks are just a function that takes a parsed document and returns
`Finding` objects.

## License

MIT — see [LICENSE](LICENSE).
