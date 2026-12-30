"""Command-line entry point for openshift-doctor.

Two ways to feed it data:
  1. Files:  osdoctor --nodes nodes.yaml --pods pods.yaml --operators co.yaml \
               --deployments deployments.yaml \
               --services services.yaml --endpoints endpoints.yaml \
               --pvcs pvcs.yaml --jobs jobs.yaml --cronjobs cronjobs.yaml \
               --routes routes.yaml --daemonsets daemonsets.yaml
     (produce them with: oc get nodes -o yaml > nodes.yaml, etc.)
  2. Live:   osdoctor --live
     (runs `oc get ... -o yaml` for you; `oc` must be logged in already)

Output is plain English with OK / WARN / FAIL lines, plus a summary.
Exit code is 1 if any FAIL is found, so it can gate a script or CI job.
Exit code is 2 when the input itself cannot be read (missing file,
malformed YAML, empty file, or something that is not `oc get -o yaml`
output) — reported in plain English, never as a traceback.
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
    "routes": "routes --all-namespaces",
    "daemonsets": "daemonsets --all-namespaces",
}


class InputError(Exception):
    """An input file that cannot be read as `oc get ... -o yaml` output."""


def _regen_hint(kind, path):
    return f"Regenerate it with: oc get {_KINDS[kind]} -o yaml > {path}"


def _load_file(kind, path):
    """Load one input file, turning every failure into a plain-English
    InputError that names the flag, the file, and how to fix it."""
    flag = f"--{kind}"
    try:
        with open(path, "r", encoding="utf-8") as fh:
            text = fh.read()
    except FileNotFoundError:
        raise InputError(
            f"could not read {flag} file {path!r}: the file does not "
            f"exist. Check the path. {_regen_hint(kind, path)}"
        ) from None
    except OSError as exc:
        raise InputError(
            f"could not read {flag} file {path!r}: {exc.strerror or exc}. "
            f"{_regen_hint(kind, path)}"
        ) from None
    try:
        doc = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        where = (
            f" at line {mark.line + 1}, column {mark.column + 1}" if mark else ""
        )
        problem = getattr(exc, "problem", None) or str(exc).splitlines()[0]
        if "expected a single document" in str(exc):
            detail = (
                "it contains more than one YAML document — pass one "
                "kind of object per file"
            )
        else:
            detail = (
                f"it is not valid YAML{where} ({problem}). The file may "
                "be truncated, or may contain an `oc` error message "
                "instead of YAML"
            )
        raise InputError(
            f"could not parse {flag} file {path!r}: {detail}. "
            f"{_regen_hint(kind, path)}"
        ) from None
    if doc is None:
        raise InputError(
            f"{flag} file {path!r} is empty, so there is nothing to "
            f"check. {_regen_hint(kind, path)}"
        )
    if not isinstance(doc, dict):
        got = "a list" if isinstance(doc, list) else f"a {type(doc).__name__}"
        raise InputError(
            f"{flag} file {path!r} does not look like `oc get -o yaml` "
            f"output: expected a YAML mapping (a List or a single "
            f"object), got {got}. Plain table output (`oc get` without "
            f"`-o yaml`) cannot be checked. {_regen_hint(kind, path)}"
        )
    return doc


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
        "--routes", help="YAML file from `oc get routes -A -o yaml`"
    )
    parser.add_argument(
        "--daemonsets", help="YAML file from `oc get daemonsets -A -o yaml`"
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
        for kind in _KINDS:
            path = getattr(args, kind)
            if path:
                try:
                    docs[kind] = _load_file(kind, path)
                except InputError as exc:
                    print(f"Error: {exc}", file=sys.stderr)
                    return 2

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
