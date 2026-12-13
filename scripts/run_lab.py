"""Build and prove the Docker, Kubernetes, or hybrid notice board deployment."""

import argparse
from datetime import datetime, timezone
import ipaddress
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4

from deploy_k8s import ROOT, deploy, kubectl, profile
from init_env import SECRET_NAMES, main as init_env, read_credentials


IMAGE = "course-notice-board:2.1.0"
MONGO_IMAGE = "mongo:8.0"
COMPOSE = ("docker", "compose", "-f", "compose.yaml", "--project-name", "course-notice-board")
EXPECTED_VOLUME = "course-notice-board_mongo-data"
PROBE = """
import json, sys
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

job = json.load(sys.stdin)
headers = {"Content-Type": "application/json"}
if job.get("password"):
    headers["X-Instructor-Password"] = job["password"]
if job.get("student_password"):
    headers["X-Student-Password"] = job["student_password"]
body = json.dumps(job["data"]).encode() if "data" in job else None
request = Request(job["url"], data=body, headers=headers, method=job.get("method"))
try:
    with build_opener(ProxyHandler({})).open(request, timeout=8) as response:
        status, output = response.status, response.read()
except HTTPError as error:
    if error.code != job.get("expected"):
        raise
    status, output = error.code, error.read()
if job.get("expected") is not None and status != job["expected"]:
    raise RuntimeError(f"Expected HTTP {job['expected']}, received {status}.")
print(output.decode())
"""
MONGO_PROBE = """
import json, os, socket
from noticeboard.store import connect_store

host, port = os.environ["MONGO_HOST"], int(os.environ["MONGO_PORT"])
with socket.create_connection((host, port), timeout=4):
    pass
database = connect_store().collection.database
database.command("ping")
print(json.dumps({"host": host, "port": port, "version": database.command("buildInfo")["version"]}))
"""


def command(*args, capture=False, env=None):
    return subprocess.run(
        args, cwd=ROOT, env=env, text=True, check=True,
        stdout=subprocess.PIPE if capture else None,
    ).stdout


def require_commands(*names):
    missing = [name for name in names if shutil.which(name) is None]
    if missing:
        raise RuntimeError("Missing runtimes on this machine: " + ", ".join(missing))


def start_minikube(minikube):
    status = subprocess.run(
        (*minikube, "status", "--format", "{{.Host}},{{.Kubelet}},{{.APIServer}}"),
        cwd=ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    )
    if status.returncode or status.stdout.strip() != "Running,Running,Running":
        command(*minikube, "start")
    else:
        print(f"Using the running Minikube profile {profile()}.", flush=True)


def wait_for(description, read, timeout=90):
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        try:
            result = read()
            if result:
                return result
        except OSError:
            pass
        sleep(.6)
    raise RuntimeError(f"Timed out waiting for {description}.")


def request(url, notice=None, password="", *, method=None, student_password="", expected=None):
    headers = {"Content-Type": "application/json"}
    if password:
        headers["X-Instructor-Password"] = password
    if student_password:
        headers["X-Student-Password"] = student_password
    data = json.dumps(notice).encode() if notice is not None else None
    try:
        req = Request(url, data=data, headers=headers, method=method)
        with build_opener(ProxyHandler({})).open(req, timeout=7) as response:
            status, result = response.status, json.load(response)
    except HTTPError as error:
        if error.code != expected:
            raise
        status, result = error.code, json.load(error)
    if expected is not None and status != expected:
        raise RuntimeError(f"Expected HTTP {expected}, received {status}.")
    return result


def test_notice(stage):
    return {
        "course": "CET322",
        "type": "lab",
        "title": f"{stage} persistence check {uuid4().hex[:8]}",
        "body": "Synthetic CET322 notice published by the deployment test.",
    }


def includes_notice(payload, notice):
    return any(
        row["id"] == notice["id"] and row["title"] == notice["title"]
        for row in payload["notices"]
    )


def notice_path(notice):
    return "/api/notices?" + urlencode({"q": notice["title"]})


def verify_student(read, notice):
    profile = read("/api/student", notice={"username": "student"}, expected=200)
    board = read(notice_path(notice), expected=200)
    recognizes_student = profile.get("role") == "student" and board.get("viewer", {}).get("role") == "student"
    if not recognizes_student or not includes_notice(board, notice):
        raise RuntimeError("The signed-in student could not read the posted notice.")
    read("/api/notices", notice=test_notice("Student permission"), expected=403)
    target = f"/api/notices/{notice['id']}"
    read(target, method="PUT", notice=test_notice("Student edit"), expected=403)
    read(target, method="PATCH", notice={"state": "archived"}, expected=403)
    read("/api/notices?state=archived", expected=403)
    if not includes_notice(read(notice_path(notice), expected=200), notice):
        raise RuntimeError("The student's denied changes altered the published notice.")
    return {
        "role": "student", "reads_notice": True, "publish_http": 403, "edit_http": 403,
        "archive_http": 403, "archive_view_http": 403,
    }


def verify_mongo_version(version):
    version = version.strip()
    if not version.startswith("8.0."):
        raise RuntimeError(f"Expected MongoDB 8.0.x, received {version!r}.")
    print(f"MongoDB server version: {version}", flush=True)
    return version


def docker_membership():
    project = "course-notice-board"
    containers = command(
        "docker", "container", "ls", "-aq", "--no-trunc",
        "--filter", f"label=com.docker.compose.project={project}", capture=True,
    ).splitlines()
    if len(containers) != 2:
        raise RuntimeError(f"Expected two Compose project containers, found {len(containers)}.")
    rows = {}
    for container in containers:
        # Inspect only fields that cannot include environment variables or credentials.
        fields = (
            '{{index .Config.Labels "com.docker.compose.service"}}\t'
            '{{.State.Status}}\t{{.Image}}\t{{json .NetworkSettings.Networks}}'
        )
        service, status, image, networks = command(
            "docker", "inspect", "--format", fields, container, capture=True,
        ).strip().split("\t", 3)
        rows[service] = {"id": container, "status": status, "image_id": image, "networks": sorted(json.loads(networks))}
    network = f"{project}_default"
    if set(rows) != {"web", "db"} or any(
        row["status"] != "running" or row["networks"] != [network] for row in rows.values()
    ):
        raise RuntimeError(f"Expected only the running web and db services on {network}.")
    print(f"Compose project has two running containers (web and db) on {network}.", flush=True)
    return rows


def mongo_volume(container):
    mounts = json.loads(command("docker", "inspect", "--format", "{{json .Mounts}}", container, capture=True))
    match = next((mount for mount in mounts if mount["Destination"] == "/data/db"), None)
    if not match or match.get("Type") != "volume" or match.get("Name") != EXPECTED_VOLUME:
        raise RuntimeError("MongoDB is missing the project named volume on /data/db.")
    return match["Name"]


def docker_trial(env, password):
    started = monotonic()
    command(*COMPOSE, "up", "-d", "--wait", "--wait-timeout", "180", env=env)
    endpoints = command(*COMPOSE, "port", "web", "8080", capture=True, env=env).strip().splitlines()
    if not endpoints:
        raise RuntimeError("Docker did not publish a host port for the board.")
    endpoint = endpoints[0]
    url = f"http://{endpoint}"
    wait_for("the Docker board", lambda: request(url + "/readyz"))
    startup = round(monotonic() - started, 2)
    before = docker_membership()["db"]["id"]
    volume = mongo_volume(before)
    notice = request(url + "/api/notices", test_notice("Docker"), password)
    if not includes_notice(request(url + notice_path(notice)), notice):
        raise RuntimeError("Docker did not return the published notice.")

    command(*COMPOSE, "up", "-d", "--no-deps", "--force-recreate", "--wait", "--wait-timeout", "180", "db", env=env)
    containers = docker_membership()
    after = containers["db"]["id"]
    if before == after or mongo_volume(after) != volume:
        raise RuntimeError("The MongoDB replacement did not attach the original volume.")
    wait_for("the Docker board after MongoDB replacement", lambda: request(url + "/readyz"))
    if not includes_notice(request(url + notice_path(notice)), notice):
        raise RuntimeError("The notice was missing after the MongoDB container was replaced.")

    version = verify_mongo_version(command(
        *COMPOSE, "exec", "-T", "db", "mongosh", "--quiet", "--norc", "--host", "127.0.0.1",
        "--eval", "db.version()", capture=True, env=env,
    ))

    def student_read(path, **kwargs):
        return request(url + path, student_password=env["STUDENT_PASSWORD"], **kwargs)

    student = verify_student(student_read, notice)
    command(*COMPOSE, "stop", "web", env=env)
    try:
        try:
            request(url + "/readyz")
        except OSError:
            web_unavailable = True
        else:
            web_unavailable = False
    finally:
        command(*COMPOSE, "up", "-d", "--no-deps", "--wait", "--wait-timeout", "180", "web", env=env)
    if not web_unavailable or not includes_notice(request(url + notice_path(notice)), notice):
        raise RuntimeError("The single-web stop and recovery did not produce the expected result.")
    containers = docker_membership()
    for row in containers.values():
        row["image_bytes"] = int(command("docker", "image", "inspect", "--format", "{{.Size}}", row["image_id"], capture=True))
    stats = command(
        "docker", "stats", "--no-stream", "--no-trunc", "--format", "{{.ID}}\t{{.MemUsage}}",
        *[row["id"] for row in containers.values()],
        capture=True,
    )
    memory_by_id = dict(line.split("\t", 1) for line in stats.splitlines())
    for row in containers.values():
        row["idle_memory"] = memory_by_id[row["id"]].split(" / ", 1)[0].strip()
    data_kib = int(command(*COMPOSE, "exec", "-T", "db", "du", "-sk", "/data/db", capture=True, env=env).split()[0])
    command(*COMPOSE, "ps", env=env)
    print(f"Docker verified at {url}. The student read notice {notice['id']} after MongoDB container replacement.", flush=True)
    return {
        "url": url, "notice_id": notice["id"], "volume": volume, "student": student,
        "old_container": before, "new_container": after,
        "containers": containers, "mongodb_version": version, "mongodb_data_kib": data_kib,
        "compose_up_to_http_ready_seconds": startup, "web_unavailable_while_stopped": web_unavailable,
    }


def ready_pods(namespace, app):
    response = kubectl(
        "-n", namespace, "get", "pods", "-l", f"app={app}", "-o", "json", capture=True
    )
    return sorted(
        pod["metadata"]["name"]
        for pod in json.loads(response)["items"]
        if not pod["metadata"].get("deletionTimestamp")
        and any(condition["type"] == "Ready" and condition["status"] == "True"
                for condition in pod.get("status", {}).get("conditions", []))
    )


def service_pods(namespace, count):
    pods = ready_pods(namespace, "notice-web")
    if len(pods) != count:
        return None
    response = kubectl(
        "-n", namespace, "get", "endpointslices", "-l", "kubernetes.io/service-name=notice-web",
        "-o", "json", capture=True,
    )
    endpoints = {
        endpoint.get("targetRef", {}).get("name")
        for item in json.loads(response)["items"]
        for endpoint in item["endpoints"]
        if endpoint.get("conditions", {}).get("ready") is True
    }
    return pods if set(pods) == endpoints else None


def pod_runtime(namespace, pod):
    scope = ("-n", namespace)
    output = kubectl(*scope, "exec", pod, "--", "cat", "/proc/1/status", capture=True)
    rss = next(line.split()[1] for line in output.splitlines() if line.startswith("VmRSS:"))
    document = json.loads(kubectl(*scope, "get", "pod", pod, "-o", "json", capture=True))
    return {"pid1_rss_kib": int(rss), "image_id": document["status"]["containerStatuses"][0]["imageID"]}


def k8s_mongo_storage(namespace):
    scope = ("-n", namespace)
    pods = ready_pods(namespace, "notice-mongo")
    if len(pods) != 1:
        raise RuntimeError(f"Expected one Ready MongoDB Pod in {namespace}, found {len(pods)}.")
    pod = pods[0]
    document = json.loads(kubectl(*scope, "get", "pod", pod, "-o", "json", capture=True))
    data_mount = next((
        mount["name"] for mount in document["spec"]["containers"][0]["volumeMounts"]
        if mount["mountPath"] == "/data/db"
    ), None)
    claim = next((
        volume.get("persistentVolumeClaim", {}).get("claimName") for volume in document["spec"]["volumes"]
        if volume["name"] == data_mount
    ), None)
    if not claim:
        raise RuntimeError("The MongoDB Pod does not use a PVC for /data/db.")
    document = json.loads(kubectl(*scope, "get", "pvc", claim, "-o", "json", capture=True))
    if document["status"]["phase"] != "Bound":
        raise RuntimeError(f"MongoDB PVC {claim} is not Bound.")
    data_kib = int(kubectl(*scope, "exec", pod, "--", "du", "-sk", "/data/db", capture=True).split()[0])
    return {"pod": pod, "pvc": claim, "pvc_phase": "Bound", "data_kib": data_kib, **pod_runtime(namespace, pod)}


def k8s_trial(namespace, password, student_password, vm_ip=None):
    scope = ("-n", namespace)
    kubectl("config", "get-contexts", profile())
    kubectl("get", "nodes", "-o", "wide")
    nodes = json.loads(kubectl("get", "nodes", "-o", "json", capture=True))["items"]
    ready_nodes = sorted(
        node["metadata"]["name"]
        for node in nodes
        if any(condition["type"] == "Ready" and condition["status"] == "True"
               for condition in node.get("status", {}).get("conditions", []))
    )
    if not ready_nodes:
        raise RuntimeError("Minikube has no ready Kubernetes node.")
    probe = "board-check-" + uuid4().hex[:8]
    kubectl(
        *scope, "run", probe, "--image", IMAGE, "--image-pull-policy=Never", "--restart=Never",
        "--command", "--", "python", "-c", "import time; time.sleep(900)",
    )

    def call(path, *, url="http://notice-web", method=None, notice=None, expected=None, as_student=False):
        job = {"url": url + path, "method": method, "expected": expected}
        if as_student:
            job["student_password"] = student_password
        elif notice is not None:
            job["password"] = password
        if notice is not None:
            job["data"] = notice
        output = kubectl(
            *scope, "exec", "-i", probe, "--", "python", "-c", PROBE,
            capture=True, input_text=json.dumps(job),
        )
        return json.loads(output)

    try:
        kubectl(*scope, "wait", "--for=condition=Ready", f"pod/{probe}", "--timeout=90s")
        before = wait_for("two Ready web Pods behind the Service", lambda: service_pods(namespace, 2))
        mongo = json.loads(kubectl(*scope, "exec", before[0], "--", "python", "-c", MONGO_PROBE, capture=True))
        verify_mongo_version(mongo["version"])
        target = (str(vm_ip), 27018) if vm_ip else ("notice-mongo", 27017)
        if (mongo["host"], mongo["port"]) != target:
            raise RuntimeError("The web Pod's authenticated MongoDB connection used an unexpected address.")
        mongo.update({"probe_web_pod": before[0], "tcp_reachable": True, "credentials_verified": True})
        if not vm_ip:
            mongo.update(k8s_mongo_storage(namespace))
        kubectl(*scope, "get", "pods", "-l", "app in (notice-web,notice-mongo)", "-o", "wide")
        kubectl(*scope, "get", "svc,pvc")
        demo = test_notice("Hybrid" if vm_ip else "Kubernetes")
        notice = call("/api/notices", notice=demo)
        path = notice_path(notice)
        if not includes_notice(call(path), notice):
            raise RuntimeError("The in-cluster Service did not return the published notice.")
        vm_url = f"http://{vm_ip}:8088" if vm_ip else None
        if vm_url and not includes_notice(call(path, url=vm_url), notice):
            raise RuntimeError("The VM board did not see the new hybrid notice.")

        removed = before[0]
        started = monotonic()
        kubectl(*scope, "delete", "pod", removed, "--wait=false")
        try:
            immediate = includes_notice(call(path), notice)
        except subprocess.CalledProcessError:
            immediate = False
        kubectl(*scope, "rollout", "status", "deployment/notice-web", "--timeout=150s")

        def replacement():
            current = service_pods(namespace, 2)
            if current and removed not in current and set(current) - set(before):
                return current
            return None

        healed = wait_for("a replacement web Pod behind the Service", replacement)
        replacement_seconds = round(monotonic() - started, 2)
        if not includes_notice(call(path), notice):
            raise RuntimeError("The notice disappeared after web Pod replacement.")
        if vm_url and not includes_notice(call(path, url=vm_url), notice):
            raise RuntimeError("The shared notice disappeared from the VM board after web Pod replacement.")
        kubectl(*scope, "get", "pods", "-l", "app=notice-web", "-o", "wide")

        started = monotonic()
        kubectl(*scope, "scale", "deployment/notice-web", "--replicas=4")
        kubectl(*scope, "rollout", "status", "deployment/notice-web", "--timeout=150s")
        scaled = wait_for("four Ready web Pods behind the Service", lambda: service_pods(namespace, 4))
        scale_seconds = round(monotonic() - started, 2)
        if not includes_notice(call(path), notice):
            raise RuntimeError("Scaling did not produce four ready Pods with the same saved notice.")

        def student_read(path, **kwargs):
            return call(path, as_student=True, **kwargs)

        student = verify_student(student_read, notice)
        if vm_url and not includes_notice(call(path, url=vm_url), notice):
            raise RuntimeError("The VM board did not read the notice published through Kubernetes.")
        kubectl(*scope, "get", "pods", "-l", "app in (notice-web,notice-mongo)", "-o", "wide")
        kubectl(*scope, "get", "svc,pvc")
        print(f"{namespace} verified. Kubernetes replaced {removed} and scaled the board to four ready web Pods.", flush=True)
        return {
            "context": profile(), "namespace": namespace, "ready_nodes": ready_nodes, "notice_id": notice["id"],
            "initial_web_pods": before, "student": student, "mongo": mongo,
            "deleted_pod": removed, "request_succeeded_after_deletion": immediate,
            "web_pods_after_replacement": healed, "replacement_seconds": replacement_seconds,
            "four_ready_pods": scaled, "scale_to_four_seconds": scale_seconds,
            "web_pod_runtime": {pod: pod_runtime(namespace, pod) for pod in scaled},
            **({"vm_board_url": vm_url, "vm_notice_remained_visible": True} if vm_url else {}),
        }
    finally:
        try:
            kubectl(*scope, "delete", "pod", probe, "--ignore-not-found", "--wait=false")
        except subprocess.CalledProcessError:
            print(f"Probe Pod cleanup is pending in {namespace}.", file=sys.stderr)


def save_results(result):
    directory = ROOT / "evidence"
    directory.mkdir(exist_ok=True)
    path = directory / f"practical-{uuid4().hex[:8]}.json"
    path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"Runner results saved to {path.relative_to(ROOT)}.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", nargs="?", default="all", choices=("all", "docker", "k8s", "hybrid"))
    parser.add_argument("--vm-ip", type=ipaddress.IPv4Address)
    parser.add_argument("--serve", action="store_true", help="Keep a local browser port open for the Kubernetes board")
    parser.add_argument("--port", type=int, help="Override the browser port used with --serve")
    parser.add_argument("--image-archive", type=Path, help="Load a Docker save archive of the web image instead of building locally")
    args = parser.parse_args()
    if (args.mode == "hybrid") != (args.vm_ip is not None):
        parser.error("Provide --vm-ip only for the hybrid run.")
    if args.vm_ip and (args.vm_ip.is_loopback or args.vm_ip.is_unspecified):
        parser.error("Use the address of the Ubuntu VM reachable from minikube.")
    if args.serve and args.mode == "docker":
        parser.error("Docker already publishes the board on a local port.")
    if args.port is not None and (not args.serve or not 1 <= args.port <= 65535):
        parser.error("Use a port from 1 to 65535 with --serve.")
    if args.image_archive and (args.mode not in {"k8s", "hybrid"} or not args.image_archive.is_file()):
        parser.error("Provide an existing web image archive for k8s or hybrid mode only.")

    result = {"started_at": datetime.now(timezone.utc).isoformat(), "mode": args.mode}
    namespace = None
    try:
        if args.mode != "docker":
            require_commands("minikube", "kubectl")
        if not args.image_archive:
            require_commands("docker")
            engine = command("docker", "info", "--format", "{{.OSType}}", capture=True).strip()
            if not engine:
                raise RuntimeError("The Docker daemon did not respond. Start Docker on the lab machine.")
            if engine != "linux":
                raise RuntimeError("Switch Docker to its Linux container engine.")
        path = ROOT / ".env"
        existing = read_credentials(path) if path.is_file() else {}
        if args.vm_ip and any(not existing.get(key) for key in SECRET_NAMES):
            raise RuntimeError("Hybrid needs the existing .env credentials used on the Ubuntu VM.")
        if args.mode in {"all", "docker"} and not all(
            existing.get(key) for key in ("MONGO_ROOT_PASSWORD", "MONGO_APP_PASSWORD")
        ):
            volumes = command("docker", "volume", "ls", "--format", "{{.Name}}", capture=True).splitlines()
            if EXPECTED_VOLUME in volumes:
                raise RuntimeError(f"Restore the MongoDB credentials for {EXPECTED_VOLUME} in .env before deploying.")
        init_env()
        credentials = read_credentials(path)
        for key in SECRET_NAMES:
            if len(credentials.get(key, "")) < 16:
                raise RuntimeError(f"{key} must have at least 16 characters in .env.")
        env = {**os.environ, **credentials}
        if not args.image_archive:
            command(*COMPOSE, "build", "web", env=env)

        if args.mode in {"all", "docker"}:
            result["docker"] = docker_trial(env, credentials["INSTRUCTOR_PASSWORD"])
        if args.mode != "docker":
            minikube = ("minikube", "-p", profile())
            start_minikube(minikube)
            image_source = str(args.image_archive.resolve()) if args.image_archive else IMAGE
            command(*minikube, "image", "load", image_source, "--overwrite")
            if args.mode != "hybrid" and not args.image_archive:
                command("docker", "pull", MONGO_IMAGE)
                command(*minikube, "image", "load", MONGO_IMAGE)
            started = monotonic()
            namespace = deploy("hybrid" if args.vm_ip else "cluster", args.vm_ip)
            rollout_seconds = round(monotonic() - started, 2)
            stage = "hybrid" if args.vm_ip else "kubernetes"
            result[stage] = k8s_trial(
                namespace, credentials["INSTRUCTOR_PASSWORD"], credentials["STUDENT_PASSWORD"], args.vm_ip,
            )
            result[stage]["manifest_apply_to_rollout_ready_seconds"] = rollout_seconds
    except (RuntimeError, OSError, subprocess.CalledProcessError, ValueError) as error:
        result.update({"status": "failed", "error": str(error)})
        save_results(result)
        print(f"Deployment stopped: {error}", file=sys.stderr)
        return 1

    result["status"] = "passed"
    save_results(result)
    if namespace and args.serve:
        port = args.port or (8082 if args.vm_ip else 8081)
        print(f"Open http://127.0.0.1:{port}. Press Ctrl+C when finished.", flush=True)
        try:
            kubectl("-n", namespace, "port-forward", "--address", "127.0.0.1", "service/notice-web", f"{port}:80")
        except KeyboardInterrupt:
            pass
        except subprocess.CalledProcessError:
            print(f"Start the browser tunnel with minikube -p {profile()} service notice-web -n {namespace} --url.", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
