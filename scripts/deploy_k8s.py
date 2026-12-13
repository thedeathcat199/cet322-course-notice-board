"""Apply the notice board manifests to the local minikube context."""

import argparse
from base64 import b64encode
import ipaddress
import json
import os
from pathlib import Path
import subprocess

from init_env import read_credentials


ROOT = Path(__file__).resolve().parents[1]
MANIFESTS = ROOT / "deploy" / "k8s"


def profile():
    return os.environ.get("MINIKUBE_PROFILE") or "minikube"


def kubectl(*args, capture=False, input_text=None):
    return subprocess.run(
        ["kubectl", "--context", profile(), *args],
        cwd=ROOT,
        check=True,
        text=True,
        stdout=subprocess.PIPE if capture else None,
        input=input_text,
    ).stdout


def apply_generated(*args, namespace=None):
    scope = ("-n", namespace) if namespace else ()
    manifest = kubectl(*scope, "create", *args, "--dry-run=client", "-o", "yaml", capture=True)
    kubectl(*scope, "apply", "-f", "-", input_text=manifest)


def verify_existing_store_credentials(scope):
    claim = kubectl(
        *scope, "get", "pvc", "mongo-data-notice-mongo-0", "--ignore-not-found", "-o", "name", capture=True,
    )
    if not claim.strip():
        return
    output = kubectl(
        *scope, "get", "secret", "board-credentials", "--ignore-not-found", "-o", "json", capture=True,
    )
    if not output.strip():
        raise RuntimeError("The MongoDB PVC already exists. Recover its board-credentials Secret before deploying.")
    saved = json.loads(output).get("data", {})
    local = read_credentials(ROOT / ".env")
    for key in ("MONGO_ROOT_PASSWORD", "MONGO_APP_PASSWORD"):
        value = local.get(key, "")
        if not value or b64encode(value.encode()).decode() != saved.get(key):
            raise RuntimeError(f"The MongoDB PVC already exists. Restore its original {key} in .env before deploying.")


def deploy(mode, vm_ip=None):
    hybrid = mode == "hybrid"
    namespace = "noticeboard-hybrid" if hybrid else "noticeboard"
    host = str(vm_ip) if hybrid else "notice-mongo"
    port = 27018 if hybrid else 27017
    label = "Hybrid" if hybrid else "Kubernetes"
    scope = ("-n", namespace)

    if not hybrid:
        verify_existing_store_credentials(scope)
    apply_generated("namespace", namespace)
    apply_generated("secret", "generic", "board-credentials", "--from-env-file=.env", namespace=namespace)
    apply_generated(
        "configmap", "board-config", f"--from-literal=MONGO_HOST={host}",
        f"--from-literal=MONGO_PORT={port}", f"--from-literal=DEPLOYMENT_LABEL={label}",
        namespace=namespace,
    )
    if not hybrid:
        apply_generated(
            "configmap", "mongo-init", "--from-file=10-noticeboard.js=deploy/mongo/init.js",
            namespace=namespace,
        )
        kubectl(*scope, "apply", "-f", str(MANIFESTS / "store.yaml"))
        kubectl(*scope, "rollout", "status", "statefulset/notice-mongo", "--timeout=240s")

    existing = kubectl(
        *scope, "get", "deployment", "notice-web", "--ignore-not-found", "-o", "name", capture=True
    )
    kubectl(*scope, "apply", "-f", str(MANIFESTS / "web.yaml"))
    if existing.strip():
        kubectl(*scope, "rollout", "restart", "deployment/notice-web")
    kubectl(*scope, "rollout", "status", "deployment/notice-web", "--timeout=180s")
    print(f"Open the board with minikube -p {profile()} service notice-web -n {namespace} --url", flush=True)
    return namespace


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("cluster", "hybrid"))
    parser.add_argument("--vm-ip", type=ipaddress.IPv4Address, help="Reachable IP of the Ubuntu VM")
    args = parser.parse_args()
    if (args.mode == "hybrid") != (args.vm_ip is not None):
        parser.error("Provide --vm-ip for hybrid mode only.")
    if args.vm_ip and (args.vm_ip.is_unspecified or args.vm_ip.is_loopback):
        parser.error("Use the Ubuntu VM address reachable from minikube.")
    if not (ROOT / ".env").is_file():
        parser.error("Create .env first with python scripts/init_env.py.")
    deploy(args.mode, args.vm_ip)


if __name__ == "__main__":
    main()
