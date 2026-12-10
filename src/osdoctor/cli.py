"""Command-line entry point for openshift-doctor.

Two ways to feed it data:
  1. Files:  osdoctor --nodes nodes.yaml --pods pods.yaml --operators co.yaml \
               --deployments deployments.yaml \
               --services services.yaml --endpoints endpoints.yaml \
               --pvcs pvcs.yaml --jobs jobs.yaml --cronjobs cronjobs.yaml
     (produce them with: oc get nodes -o yaml > nodes.yaml, etc.)
  2. Live:   osdoctor --live
     (runs `oc get ... -o yaml` for you; `oc` must be logged in already)

Output is plain English with OK / WARN / FAIL lines, plus a summary.
Exit code is 1 if any FAIL is found, so it can gate a script or CI job.
"""

import argparse
import subprocess
import sys

import yaml

from . import __version__
from .checks import run_all, summarize

_KINDS = {
    "nodes": "nodes",
    "pods": "pods --all-namespaces",
    "operators": "clusteroperators",
    "deployments": "deployments --all-namespaces",
    "services": "services --all-namespaces",
    "endpoints": "endpoints --all-namespaces",
    "pvcs": "persistentvolumeclaims --all-namespaces",
    "jobs": "jobs --all-namespaces",
    "cronjobs": "cronjobs --all-namespaces",
}


def _load_file(path):
    with open(path, "r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def _load_live(kind):
    cmd = ["oc", "get"] + _KINDS[kind].split() + ["-o", "yaml"]
    out = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return yaml.safe_load(out.stdout)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="osdoctor",
        description="Plain-English health checks for OpenShift/Kubernetes clusters.",
    )
    parser.add_argument("--nodes", help="YAML file from `oc get nodes -o yaml`")
    parser.add_argument("--pods", help="YAML file from `oc get pods -A -o yaml`")
    parser.add_argument(
        "--operators", help="YAML file from `oc get clusteroperators -o yaml`"
    )
    parser.add_argument(
        "--deployments", help="YAML file from `oc get deployments -A -o yaml`"
    )
    parser.add_argument(
        "--services", help="YAML file from `oc get services -A -o yaml`"
    )
    parser.add_argument(
        "--endpoints", help="YAML file from `oc get endpoints -A -o yaml`"
    )
    parser.add_argument(
        "--pvcs", help="YAML file from `oc get pvc -A -o yaml`"
    )
    parser.add_argument(
        "--jobs", help="YAML file from `oc get jobs -A -o yaml`"
    )
    parser.add_argument(
        "--cronjobs", help="YAML file from `oc get cronjobs -A -o yaml`"
    )
    parser.add_argument(
        "--live", action="store_true", help="Query a live cluster with `oc`"
    )
    parser.add_argument("--version", action="version", version=__version__)
    args = parser.parse_args(argv)

    docs = {}
    if args.live:
        for kind in _KINDS:
            try:
                docs[kind] = _load_live(kind)
            except Exception as exc:  # oc missing / not logged in / not OpenShift
                print(f"WARN: could not fetch {kind} from live cluster: {exc}")
    else:
        if args.nodes:
            docs["nodes"] = _load_file(args.nodes)
        if args.pods:
            docs["pods"] = _load_file(args.pods)
        if args.operators:
            docs["operators"] = _load_file(args.operators)
        if args.deployments:
            docs["deployments"] = _load_file(args.deployments)
        if args.services:
            docs["services"] = _load_file(args.services)
        if args.endpoints:
            docs["endpoints"] = _load_file(args.endpoints)
        if args.pvcs:
            docs["pvcs"] = _load_file(args.pvcs)
        if args.jobs:
            docs["jobs"] = _load_file(args.jobs)
        if args.cronjobs:
            docs["cronjobs"] = _load_file(args.cronjobs)

    if not docs:
        parser.print_help()
        print("\nNothing to check: pass at least one file, or use --live.")
        return 2

    findings = run_all(docs)
    for f in findings:
        print(f"[{f.severity}] ({f.check}) {f.message}")
    counts = summarize(findings)
    print(
        f"\nSummary: {counts['OK']} OK, {counts['WARN']} warning(s), "
        f"{counts['FAIL']} failure(s)."
    )
    return 1 if counts["FAIL"] else 0


if __name__ == "__main__":
    sys.exit(main())
