# Changelog

## Unreleased

## 0.7.0 — 2026-12-30

- New check: **DaemonSets not ready on every node** — a node agent
  ready on none of its desired nodes fails; ready on only some
  warns, as do misscheduled pods, a DaemonSet scheduled on zero
  nodes (its selector/affinity/tolerations may match nothing), and
  a RollingUpdate rollout that has not finished (OnDelete
  DaemonSets are exempt).
- New `--daemonsets` CLI option; `--live` mode now fetches
  DaemonSets too.
- Added `examples/sample-daemonsets.yaml`.

## 0.6.0 — 2026-12-26

- New check: **Routes not admitted** (OpenShift) — a route rejected
  by every router (`Admitted=False`, commonly `HostAlreadyClaimed`
  when another route owns the hostname) fails, since its hostname
  will not serve the application; a route no router has picked up
  yet warns. Admission on any one router is enough.
- New `--routes` CLI option; `--live` mode now fetches routes too.
- Added `examples/sample-routes.yaml`.
- Clearer input errors: a missing file, malformed YAML (with line and
  column), a multi-document file, an empty file, or plain table output
  passed instead of `-o yaml` now produces a plain-English error naming
  the flag and file, plus the `oc get ... -o yaml` command to
  regenerate it, and exits with code 2 — instead of a Python traceback.
- README: new Troubleshooting section (exit codes 0/1/2, the input
  errors above, why a check may not run, file mode vs `--live`).
- Added `examples/sample-operators.yaml` (one healthy, one Degraded,
  one not Available cluster operator) and README walkthroughs for
  the cluster-operator and deployments checks, so every check now
  has a runnable bundled example.

## 0.5.0 — 2026-12-14

- New check: **Node capacity vs allocated requests** — sums the
  CPU/memory requests of the pods scheduled on each node (init
  containers count at their peak; finished and unscheduled pods
  reserve nothing) and compares them with the node's allocatable
  CPU/memory: 90%+ promised warns, over 100% (overcommitted) fails.
  Runs automatically when both `--nodes` and `--pods` are supplied,
  including `--live`.
- Added `examples/sample-capacity-nodes.yaml` and
  `examples/sample-capacity-pods.yaml`.

## 0.4.0

- New checks: **Jobs failing or never completing** and **CronJobs not
  running on schedule** — a Job whose Failed condition is True fails
  (with its reason, e.g. BackoffLimitExceeded); failed pods on an
  unfinished Job, a stalled Job with no active pods, and a suspended
  Job warn. A suspended CronJob, one that has never been scheduled,
  and one that has been scheduled but never succeeded warn.
- New `--jobs` and `--cronjobs` CLI options; `--live` mode now fetches
  both.
- Added `examples/sample-jobs.yaml` and `examples/sample-cronjobs.yaml`.

## 0.3.0

- New check: **PersistentVolumeClaims not Bound** — flags claims stuck
  Pending (WARN: no storage provisioned yet, so pods mounting the
  claim cannot start) or Lost (FAIL: the volume is gone). Claims with
  no phase reported yet warn as well.
- New `--pvcs` CLI option; `--live` mode now fetches PVCs too.
- Added `examples/sample-pvcs.yaml`.

## 0.2.0

- New check: **Services with no endpoints** — flags Services whose
  selector matches no ready endpoint (no Endpoints object, or one with
  no addresses). ExternalName Services and Services without a selector
  are skipped, and passing `--services` without `--endpoints` warns
  instead of guessing.
- New `--services` and `--endpoints` CLI options; `--live` mode now
  fetches both.
- Added `examples/sample-services.yaml` and
  `examples/sample-endpoints.yaml`.
- New check: **Deployments** — flags workloads whose available replicas are
  below the desired count (FAIL when zero are available, WARN when some but
  not all are up).
- Pods check now also catches `ImagePullBackOff` / `ErrImagePull` — a pod
  that cannot pull its container image is a FAIL with a plain-English reason.
- New `--deployments` CLI option and a `--version` flag; `--live` mode now
  fetches deployments too.
- Added GitHub Actions CI: the test suite runs on every push and pull request.
- Added `examples/sample-deployments.yaml`.

## 0.1.0

- First release: node, pod, and cluster-operator health checks from saved
  `oc get ... -o yaml` output or a live cluster, with OK / WARN / FAIL
  plain-English reporting.
