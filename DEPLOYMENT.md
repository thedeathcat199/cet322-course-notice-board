# CET322 laptop deployment

**December 14 source update.** The app adds the night-city layout, grid and list views, keyboard navigation in the notice reader, and nine sample notices for fresh databases. The screenshots, logs, live database contents, and laptop-specific launcher stay with the private deployment package. The measurements below describe the original lab runs, not a new benchmark of this source update.

Verified 7 December 2026 on the Windows 11 Pro laptop. All four boards returned HTTP 200 for `/`, `/healthz`, and `/readyz`. The CSS and JavaScript served by each board matched the updated project byte for byte.

| Stage | Browser address | Result |
| --- | --- | --- |
| Ubuntu VM | [192.168.59.10:8088](http://192.168.59.10:8088) | Ubuntu 24.04.5 on Oracle VirtualBox 7.2.20, Nginx, Python web service, and native MongoDB 8.0.38. A Windows request published a notice and read back the same ID. |
| Docker | [127.0.0.1:8080](http://127.0.0.1:8080) | Docker Engine 29.1.3 in Linux mode and Compose 2.40.3 run in the Ubuntu guest. Exactly `web` and `db` share `course-notice-board_default`. MongoDB 8.0.38 kept the test notice after the database container was replaced on `course-notice-board_mongo-data` at `/data/db`. |
| Kubernetes | [127.0.0.1:8091](http://127.0.0.1:8091) | Minikube 1.39.0, kubectl and Kubernetes 1.37.0, context `noticeboard`. One Ready node, two initial Ready web Pods behind the Service, and one MongoDB 8.0.38 Pod on a Bound 1 GiB PVC. The same notice was readable after one web Pod was replaced and at four Ready replicas. |
| Hybrid | [127.0.0.1:8082](http://127.0.0.1:8082) | The Stage 2 image ran on the same Minikube node. A web Pod connected and authenticated to native MongoDB 8.0.38 at `192.168.59.10:27018`. The listener was on the private interface and loopback. The same notice was readable from the hybrid Service and VM board after a single replacement and again after all four web Pods rolled. |

Kubernetes uses port **8091** on Windows because the existing VMware NAT service owns `0.0.0.0:8081`. VirtualBox hosted Stage 1 as required by the brief. VMware's listener is the only VMware-related difference in this run. The Windows Docker URL forwards over SSH to the guest's loopback port 8080. The local Kubernetes URLs use `kubectl port-forward`. The direct Service addresses from Windows are [192.168.59.100:31911](http://192.168.59.100:31911) and [192.168.59.100:30480](http://192.168.59.100:30480). Reopen a local port forward after replacing the specific Pod it selected.

## Existing data and fixes

- The original Phase 1 Nginx board, Gunicorn service, and PostgreSQL data were inspected. The original Nginx board still responds on VM port 80. The new app uses loopback port 8008 behind Nginx on 8088. A read-only PostgreSQL export copied both legacy notices into MongoDB. Repeating it inserted zero records. The earlier Docker volume and Kubernetes PostgreSQL PVC were retained.
- The VM installer passed a stray argument to the SQLite importer. No older notice SQLite database was present in the VM paths inspected. A synthetic fixture reproduced the failure, then imported one notice and zero on repeat after the fix.
- The Ubuntu guest panicked during first startup of the Docker MongoDB volume. The guest was recovered with one vCPU. MongoDB's missing administrator and application users were initialized on the existing volume using the original credentials. Compose now checks database readiness using application authentication. The full Docker test passed again with the new health check.
- The runner could stall by invoking Minikube startup and downloading a preload for an already running profile. It now reuses the running profile, supports loading the Linux Engine's image archive from Windows, checks retained MongoDB credentials, and records version, storage, role denials, replacement and scaling evidence. Both Minikube runs passed with the updated launcher.
- The existing GUI gained clearer role buttons, spacing and phone-width layout, visible keyboard focus, and readable success and error feedback. Windows Chrome tested instructor publish, edit, pin, archive and restore, then student sign-in, search, course and type filters, reading and sign-out on Ubuntu and Docker. Student publish, edit, archive and archived-feed requests all returned HTTP 403. All four live deployments passed the phone-width, label, and keyboard focus checks.

## Brief Table 7 measurements

| Measure | Ubuntu VM | Docker | Kubernetes | Hybrid |
| --- | --- | --- | --- | --- |
| Startup | 0.781 s median from warm web start to HTTP readiness, three runs | 17.42 s from prepared Compose startup to readiness with cached images | 233.34 s from manifest application through rollout readiness, including the first MongoDB image pull | 34.39 s from manifest application through rollout readiness, with the VM database already running |
| Disk | 226.70 MiB for app and native database data | 46.10 MB web image and 322.88 MB MongoDB image, plus 201.39 MiB allocated database data after scaling test | 46.1 MB web image and 323 MB MongoDB image, plus 200.56 MiB allocated in the PVC | 46.1 MB web image plus the 200.75 MiB shared native database data measured on the VM |
| Idle memory | 216.66 MiB median across the Nginx, web and MongoDB service cgroups | 23.62 MiB web and 97.98 MiB MongoDB from Docker stats | About 136.4 MiB combined main process RSS across four web Pods, plus 188.4 MiB MongoDB main process RSS | About 138.0 MiB combined main process RSS across four web Pods, plus the VM's native MongoDB cgroup, about 192.4 MiB |
| When one web instance stopped | Nginx returned HTTP 502. The notice was present after restart. | The board was unavailable while its web container was stopped. The notice was present after restart. | A Service read succeeded after deletion. Replacement took 25.05 s. | A Service read succeeded after deletion. Replacement took 24.81 s. The shared notice also survived the 68.76 s rollout of all four web Pods. |
| Effort to run four | Three transient web services and a temporary Nginx upstream. Four routed copies ready in 2.736 s. | Three temporary web containers joined the existing network and all four read the notice in 32.61 s. The original browser route stayed on the primary container. The three extras were removed. | One scale command from two to four. Ready in 21.42 s. | One scale command from two to four. Ready in 29.08 s. |

Startup scopes, disk accounting and memory accounting differ by stage. The VM's own kernel and userspace boot took 66.927 s. Its 6,788 MiB host-side VM disk total includes Ubuntu, legacy services and Docker. Kubernetes memory values are sums of main process RSS snapshots after scaling. Docker uses per-container stats and Ubuntu uses service cgroups. The hybrid database is counted once in the hybrid row. The Kubernetes replacement check establishes an observed successful Service read, rather than a continuous uptime measurement.

## Brief cross-check

The supplied project brief's page 3 matches the four live models and the repeatable setup in [README.md](README.md). The README includes the hybrid diagram and placement rationale. Page 4 lists the deployment tools used and examples of data stores. This deployment uses MongoDB 8.0.38 as requested. Page 5 identifies the course notice board under Track B Education. The comparison above follows Table 7 on page 8.

The working folder on the laptop holds the private `.env`. The shareable ZIP contains the updated source and evidence and excludes credentials. The stack currently has one primary VM web service, the normal two-container Compose project, and four Ready web Pods in each Minikube deployment.
