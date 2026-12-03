# Changelog

## Unreleased

- New check: **Services with no endpoints** — flags Services whose
  selector matches no ready endpoint (no Endpoints object, or one with
  no addresses). ExternalName Services and Services without a selector
  are skipped, and passing `--services` without `--endpoints` warns
  instead of guessing.
- New `--services` and `--endpoints` CLI options; `--live` mode now
  fetches both.
- Added `examples/sample-services.yaml` and
  `examples/sample-endpoints.yaml`.

## 0.1.0

- First release: node, pod, and cluster-operator health checks from saved
  `oc get ... -o yaml` output or a live cluster, with OK / WARN / FAIL
  plain-English reporting.
