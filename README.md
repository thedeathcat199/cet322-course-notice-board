# CET322 Course Notice Board

Students can sign in to a read-only view, then search and filter published notices. Instructors can publish, edit, pin, and archive notices, then restore them when needed. The web app connects directly to MongoDB using PyMongo and a database-specific user.

The December update adds the night-city theme, grid and list views, a keyboard-navigable notice reader, and nine sample notices for new databases. The app uses Python's built-in HTTP server, not Flask. See [How it works](docs/HOW_IT_WORKS.md) for the request flow and [Deployment notes](DEPLOYMENT.md) for the four lab setups. This repository contains source and templates, not a live service or database.

## Run the Docker and Kubernetes lab

Start Docker Desktop with Linux containers on Windows, or start Docker Engine on Ubuntu. Have Python 3.10+, Docker Compose v2, minikube, and kubectl on the same machine. Open a terminal in this project folder.

**Windows PowerShell**

    py -3 scripts/run_lab.py all --serve

**Ubuntu**

    python3 scripts/run_lab.py all --serve

If your existing minikube profile is stopped, the script starts it. On the first run Docker downloads the Python base and MongoDB images. The script generates the lab credentials in .env and reuses them on subsequent runs.

The Docker board opens at http://127.0.0.1:8080. The Kubernetes board opens at http://127.0.0.1:8081 when the runner opens its tunnel. Keep that terminal running to use the Kubernetes URL. Stopping the tunnel leaves the Deployment running.

Set `MINIKUBE_PROFILE` to select an existing named profile and its corresponding kubectl context. If a local port is occupied, pass `--serve --port` with an available port.

When Docker Engine runs on a separate Linux host, run Docker mode from the checkout on that host. To deploy its web image from Windows, save the image on the Engine host and copy the archive to Windows.

    docker save -o notice-web.tar course-notice-board:2.1.0

Run the Kubernetes or hybrid checks against the archive from the Windows checkout. The cluster loads that image without requiring a Windows Docker daemon. Cluster mode pulls `mongo:8.0` in Minikube when the image is absent from the node.

    $env:MINIKUBE_PROFILE = 'noticeboard'
    py -3 scripts/run_lab.py k8s --image-archive C:\path\notice-web.tar --serve --port 8091
    py -3 scripts/run_lab.py hybrid --image-archive C:\path\notice-web.tar --vm-ip VM_IP --serve

Choose **Instructor sign-in** and enter INSTRUCTOR_PASSWORD from the local .env to unlock the editor. Choose **Student sign-in**, enter the username **student**, and use STUDENT_PASSWORD from the same .env. The signed-in student can read the published feed. The server rejects publishing, editing, archiving, and archive-list requests from a student.

| Run | What it verifies |
| --- | --- |
| all --serve | Runs the Docker and Kubernetes checks and opens the Kubernetes browser port |
| docker | Checks two project containers and their shared network, replaces MongoDB while preserving its named volume, stops and recovers the web instance, and verifies student permissions |
| k8s --serve | Checks the node, MongoDB PVC, and Service endpoints, replaces one of two web Pods, scales to four, and verifies that the student can still read the notice |
| hybrid --vm-ip VM_IP --serve | Verifies TCP and MongoDB authentication from a web Pod, then checks the same notice on the Service and VM board before and after Pod replacement |

The runner prints real container and Pod results. The evidence directory receives a JSON file for each verified run. Docker and minikube use independent data stores. The hybrid board and VM board use the same database.

## Match to the assignment

Source brief is SUTech CET 322, *One Service, Four Ways* (`1. CET322_Course_Project(1).pdf`, academic year 2026/2027). Pages 3–5 cover the four deployment models and Track B. Page 8, Table 7 specifies the five comparison measures.

| Brief | Implementation |
| --- | --- |
| Track B Education, page 5 | Instructors post announcements and students read them. A synthetic student account demonstrates the two roles. |
| Stage 1, page 3 | Nginx on Ubuntu forwards to the web app. Native MongoDB stores notices on the VM. The brief specifies VirtualBox. |
| Stage 2, page 3 | Two Docker containers share a Compose network. The web container serves the board and the MongoDB container mounts a named volume. |
| Stage 3, page 3 | Minikube runs two web replicas behind a Service and one MongoDB Pod with persistent storage. The live check deletes one web Pod, waits for replacement, and scales the web Deployment to four. |
| Stage 4, pages 3–4 | The same Docker image runs the web Pods on minikube. They reach MongoDB by the Ubuntu VM's private IP. |

A Kubernetes node is the machine that runs Pods. The rubric asks for two web replicas, which a single ready minikube node can host. The in-cluster MongoDB Pod is a separate workload.

The hybrid deployment reuses the Stage 2 image and the Stage 3 Minikube cluster. The cluster hosts the web replicas so that the Service stays available during single-Pod replacement and the Deployment can scale independently. The Stage 1 Ubuntu VM owns MongoDB and its disk so both boards read the same records. The web Pods reach MongoDB on the VM's private interface. Nginx continues to serve the VM board through its local web process.

```mermaid
flowchart LR
    browser[Windows browser]
    image[Stage 2 web image]
    subgraph minikube[Stage 3 Minikube cluster]
        service[Hybrid web Service]
        web[Hybrid web Deployment]
        service --> web
    end
    subgraph vm[Stage 1 Ubuntu VM]
        nginx[Nginx on port 8088]
        vmweb[Native web service]
        mongo[(Native MongoDB 8.0)]
        nginx --> vmweb --> mongo
    end
    browser -->|Hybrid browser tunnel| service
    browser -->|VM board| nginx
    image -.-> web
    web -->|VM private address, TCP 27018| mongo
```

### Read the measurements

The runner logs Compose startup through HTTP readiness and Kubernetes manifest application through rollout readiness. Those times describe the operations as run, including any required Compose image download. The runner records per-container idle memory in Docker and per-Pod main process resident memory in Kubernetes. The MongoDB data measurements report allocated space under `/data/db`. Container runtime image sizes are separate from data space. To inspect the cached images on a containerd Minikube node, run `minikube -p noticeboard ssh -- sudo crictl images` with your profile name.

For the standalone VM, record HTTP readiness after starting its services, use the Linux service processes' idle RSS, and measure the MongoDB data directory with `du -sk`. Stopping the VM or Compose web process removes that board's sole web instance until it starts again. Kubernetes and hybrid use one scale command per Deployment. Four VM web processes require distinct ports and an Nginx upstream. Four Compose web replicas require changing the fixed public port arrangement and adding routing to those replicas.

## Watch the Docker checks yourself

    python3 scripts/init_env.py
    docker compose build web
    docker compose up -d --wait
    docker compose ps
    docker volume inspect course-notice-board_mongo-data

Open the Docker board, unlock the editor, and publish a synthetic notice. Replace the MongoDB container and reload the board.

    docker compose up -d --no-deps --force-recreate --wait db
    docker compose ps

The web container reaches the database as db on port 27017. MongoDB stores its files in the mongo-data volume, mounted at /data/db. The database health check authenticates with the same database-specific account as the web container. MongoDB has no published host port.

## Watch Kubernetes self-healing and scaling

    python3 scripts/init_env.py
    minikube start
    docker compose build web
    minikube image load course-notice-board:2.1.0
    docker pull mongo:8.0
    minikube image load mongo:8.0
    python3 scripts/deploy_k8s.py cluster
    kubectl --context minikube -n noticeboard get deployment,statefulset,pods,svc,pvc
    minikube service notice-web -n noticeboard --url

Choose a web Pod from the output and substitute its name in the deletion command. Watch the replacement become Ready before you scale.

    kubectl --context minikube -n noticeboard delete pod REPLACE_WITH_WEB_POD
    kubectl --context minikube -n noticeboard get pods -l app=notice-web -w
    kubectl --context minikube -n noticeboard scale deployment/notice-web --replicas=4
    kubectl --context minikube -n noticeboard rollout status deployment/notice-web

The web Deployment owns the replica count. Its Service routes to ready web Pods. MongoDB runs as a one-replica StatefulSet with its own persistent volume claim. A new web Pod can read the same data as soon as MongoDB passes the readiness check.

## Ubuntu VM and hybrid

The VM runs Nginx and native MongoDB Community 8.0. The installer can install MongoDB from the official Ubuntu repository on supported Ubuntu releases. Use the course-approved hypervisor and a private guest address reachable from minikube.

1. Generate .env on the Docker host and copy the same file privately into the project folder on the Ubuntu VM.
2. Run the installer inside the VM, then open http://VM_IP:8088 from the host.
3. Publish a synthetic notice and keep that page open.

    bash deploy/vm/install.sh
    sudo systemctl status noticeboard-mongo noticeboard-web nginx --no-pager

For the hybrid run, keep MongoDB on the same VM and bind it to the VM's actual private IP as well as loopback. Edit the service with sudo systemctl edit noticeboard-mongo and add this override, replacing the example IP.

    [Service]
    Environment="MONGO_BIND=127.0.0.1,192.168.56.101"

Then restart MongoDB and check the listener on the VM.

    sudo systemctl restart noticeboard-mongo
    ss -ltn | grep ':27018'

Allow TCP 27018 from the minikube network if the VM firewall is active. On the Docker host, run the hybrid check with your actual VM IP. Use py -3 on Windows.

    python3 scripts/run_lab.py hybrid --vm-ip 192.168.56.101 --serve

Open http://127.0.0.1:8082. The hybrid web Pods use the same container image and point to MongoDB at the Ubuntu VM IP on port 27018. A notice posted through the hybrid page also appears on the VM page.

## Existing data and troubleshooting

The VM installer imports notices from an earlier SQLite VM database if it finds one. The import is repeatable. To import an earlier Docker SQLite volume after the MongoDB stack is healthy, run the following command if that volume exists.

    docker compose run --rm --no-deps -v course-notice-board_notices:/legacy:ro web python -m noticeboard.import_sqlite /legacy/notices.db --origin docker --host db --port 27017

MongoDB users are initialized when the data directory is empty. Keep the credentials from the first run for an existing volume or PVC. For hybrid mode, use the `.env` already used on the Ubuntu VM. For a Kubernetes PVC, the runner checks the local MongoDB values against the associated Secret before it applies changes.

An interruption during MongoDB's first startup can leave a populated data directory with incomplete user setup. Preserve the volume and the original `.env`. Recover the database users with the existing administrator credentials. When no users exist, MongoDB supports first-user initialization from inside the database container. See [MongoDB's first-user procedure](https://www.mongodb.com/docs/v8.0/core/localhost-exception/).

- If Docker cannot start, check docker info and confirm the Linux engine is running.
- If web stays unhealthy, use docker compose logs --tail 60 db web. For Kubernetes, use kubectl --context minikube -n noticeboard get pods,pvc and kubectl --context minikube -n noticeboard logs deployment/notice-web.
- If the hybrid app stays unready, check the VM address, the MongoDB listener on port 27018, and that the VM and Kubernetes use the same MongoDB application password.
- When you need to remove a Docker container after a demo, run docker compose down to keep the named volume. The JSON evidence records the container IDs before and after replacement.

Keep .env private. Use synthetic notice content in the course demo.

## Official setup references

- [MongoDB Docker image and initialization](https://hub.docker.com/_/mongo)
- [MongoDB Community installation on Ubuntu](https://www.mongodb.com/docs/v8.0/tutorial/install-mongodb-on-ubuntu/)
- [minikube Docker driver](https://minikube.sigs.k8s.io/docs/reference/drivers/docker/)
- [Kubernetes StatefulSets](https://kubernetes.io/docs/concepts/workloads/controllers/statefulset/)
