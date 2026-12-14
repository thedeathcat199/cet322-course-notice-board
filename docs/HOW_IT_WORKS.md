# How the Course Notice Board works

The browser draws the board. A Python web server handles its requests. MongoDB stores the notices. Start with those three parts and follow one click.

```mermaid
flowchart LR
    browser[Browser] -->|HTTP request| web[Python web server]
    web -->|PyMongo reads or writes| mongo[(MongoDB)]
    mongo -->|Saved document or search results| web
    web -->|HTML, CSS, JavaScript, or JSON| browser
```

## Follow a click on Publish notice

1. **Open the board.** `BoardHandler.do_GET()` in [noticeboard/web.py](../noticeboard/web.py) serves `/` as `index.html`. The HTML tells the browser to fetch `board.css` and `board.js`. The JavaScript calls `loadNotices()` for the first feed.
2. **Sign in as instructor.** The sign-in form in [noticeboard/static/index.html](../noticeboard/static/index.html) has a submit handler in [noticeboard/static/board.js](../noticeboard/static/board.js). Its `api()` function sends `POST /api/instructor` with the supplied password in the `X-Instructor-Password` header. The Python handler checks the password. On success, JavaScript shows the editor and keeps the credential in page memory for later requests.
3. **Fill in the editor and publish.** The notice form's submit handler collects `course`, `type`, `title`, `body`, `due_date`, and `pinned`. It serializes those fields as JSON text and sends `POST /api/notices` to the same address that served the board.
4. **Authorize and validate.** `BoardHandler.do_POST()` checks instructor access. Then `RequestHandler.read_json()` parses the body and `validate_notice()` checks the fields, normalizes the course code, and checks the notice type and due date. Both helpers live in [noticeboard/common.py](../noticeboard/common.py).
5. **Save to MongoDB.** `NoticeStore.add()` in [noticeboard/store.py](../noticeboard/store.py) adds `state = published` and a timestamp, then calls PyMongo's `insert_one()` on the `notices` collection inside the `noticeboard` database. The connection comes from `connect_store()` and uses the database's `noticeboard` application user.
6. **Refresh the screen.** Python returns HTTP `201` with the saved notice as JSON. JavaScript shows **Notice published.** and calls `loadNotices()` again. That sends `GET /api/notices`, Python calls `NoticeStore.list()`, and `noticeCard()` renders the returned records as cards.

The same feed request handles search and filters. JavaScript puts the course, type, search text, and view in the URL query string. Python validates them in `notice_filters()`. `NoticeStore.list()` asks MongoDB to match them and returns pinned notices first, then newer notices.

| Action | Browser request | Python and MongoDB behavior |
| --- | --- | --- |
| Edit or change the pin | `PUT /api/notices/<id>` | Validates the form and updates that record via `NoticeStore.update()`. |
| Archive or restore | `PATCH /api/notices/<id>` | Sets the record's `state` to `archived` or `published`. The document stays in MongoDB. |
| Sign in as student | `POST /api/student` | Checks the demo username `student` and the student password, then returns the student profile. |
| Read the published board | `GET /api/notices?state=published` | Returns the published feed for guests, students, and instructors. |
| Read the archive | `GET /api/notices?state=archived` | Requires instructor access. Students receive HTTP `403` for this request and for publish, edit, and archive attempts. |

## The same path in all four deployments

Each Python instance serves the same files and uses the same functions above. The connection settings decide which MongoDB instance receives the request.

| Deployment | From the browser to Python | From Python to MongoDB | Where the data lives |
| --- | --- | --- | --- |
| Ubuntu VM | Windows browser → VM Nginx on port `8088` → native Python service on `127.0.0.1:8008` | `127.0.0.1:27018` inside the Ubuntu VM | Native VM data directory `/var/lib/course-notice-board/mongo-data`. |
| Docker | Browser → published port `8080` → `web` container on port `8080` | Compose network hostname `db` on port `27017` | Named volume `course-notice-board_mongo-data` mounted into `db` at `/data/db`. |
| Kubernetes | Local browser port → `kubectl port-forward` for Service `notice-web` → a web Pod on port `8080` | In-cluster Service `notice-mongo` on port `27017` → one MongoDB Pod | PersistentVolumeClaim `mongo-data-notice-mongo-0` mounted at `/data/db`. |
| Hybrid | Local browser port `8082` → `kubectl port-forward` for Service `notice-web` in `noticeboard-hybrid` → a web Pod | Private IP of the Ubuntu VM on TCP `27018` | The same native VM database used by the Ubuntu board. |

The Windows Docker route in the laptop deployment uses an SSH tunnel into the Ubuntu guest where Docker Engine runs. Kubernetes normally uses local port `8081`. The verified laptop run used `8091` because `8081` was occupied. The Kubernetes Service selects web Pods, and a local port-forward picks one of its backends for the browser connection. The Deployment replaces Pods and manages how many web copies run. The storage stays with MongoDB when a web copy stops.

See the commands in [README.md](../README.md) and the verified addresses in [DEPLOYMENT.md](../DEPLOYMENT.md).

## The bare or “naked” app

The minimal setup is one Python web process, one MongoDB server, and a browser that connects directly to Python. An initialized MongoDB database must be reachable and have the `noticeboard` user with `readWrite` access to the `noticeboard` database. Python needs the PyMongo package from [requirements.txt](../requirements.txt).

Once MongoDB and the environment are ready, the same app starts from the project root with `python -m noticeboard.web`. This enters `main()` in `web.py`, calls `connect_store()`, and starts Python's built-in `ThreadingHTTPServer`. The default browser address is `http://127.0.0.1:8080`, and the default MongoDB address is `127.0.0.1:27017`.

The files used by an ordinary request are `noticeboard/web.py`, `noticeboard/common.py`, `noticeboard/store.py`, and the page, scripts, artwork and fonts in `noticeboard/static/`. `APP_BIND` and `APP_PORT` control where Python listens. `MONGO_HOST` and `MONGO_PORT` tell it where to connect. `DEPLOYMENT_LABEL` changes the name shown at the bottom of the board. Supply `INSTRUCTOR_PASSWORD`, `STUDENT_PASSWORD`, and `MONGO_APP_PASSWORD` to the Python process as environment variables. The MongoDB root credential belongs to database setup. The web process uses the database-specific application credential.

The extra deployment files add the following layers.

- **Ubuntu VM.** `systemd` starts the native Python and MongoDB processes and restarts them on failure. Nginx accepts the browser connection and forwards HTTP to Python.
- **Docker.** The `Dockerfile` packages Python, PyMongo, and the `noticeboard/` files as an image. Compose starts the web and database containers, publishes the web port, and connects the named volume to MongoDB.
- **Kubernetes.** The same web image runs in multiple Pods. The Service gives them a stable address, and the Deployment handles replacement and scaling. A StatefulSet runs MongoDB with its persistent claim.
- **Hybrid.** Kubernetes runs the web Pods. The VM continues to run MongoDB and own the data. The Pods receive the VM address from deployment configuration.

## Where to make a change

| Change | File to start in | Code to look for |
| --- | --- | --- |
| Headings, button captions, form labels, and fields | [noticeboard/static/index.html](../noticeboard/static/index.html) | The page header, `login-form`, `student-login`, `notice-form`, and filter controls. |
| Color, spacing, cards, phone layout, and focus | [noticeboard/static/board.css](../noticeboard/static/board.css) | `.masthead`, `.filters`, `.notice`, `:focus-visible`, and the phone-width media query. |
| Clicks, client feedback, and how a card looks when rendered | [noticeboard/static/board.js](../noticeboard/static/board.js) | The form and filter event listeners, `api()`, `setStatus()`, `loadNotices()`, and `noticeCard()`. |
| URLs and which role can use them | [noticeboard/web.py](../noticeboard/web.py) | `STATIC_FILES`, `notice_filters()`, and the HTTP methods on `BoardHandler` inside `handler_for()`. |
| Server-side form rules | [noticeboard/common.py](../noticeboard/common.py) | `NOTICE_TYPES`, `course_code()`, and `validate_notice()`. |
| MongoDB connection, ordering, seed records, and writes | [noticeboard/store.py](../noticeboard/store.py) | `connect_store()`, `NOTICE_ORDER`, `starter_notices`, and `NoticeStore.prepare()`, `.list()`, `.add()`, and `.update()`. |
| Docker image, public port, network, or volume | [Dockerfile](../Dockerfile) and [compose.yaml](../compose.yaml) | Image contents and entry point in the Dockerfile. Services, port mapping, named volume, and health checks in Compose. |
| Kubernetes web replica count, ports, or probes | [deploy/k8s/web.yaml](../deploy/k8s/web.yaml) | `Deployment` controls the web Pods. `Service` gives those Pods a stable address. |
| Kubernetes MongoDB image or storage | [deploy/k8s/store.yaml](../deploy/k8s/store.yaml) | `StatefulSet`, MongoDB Service, and `volumeClaimTemplates`. |
| Kubernetes or hybrid database address | [scripts/deploy_k8s.py](../scripts/deploy_k8s.py) | `deploy()` creates the `board-config` ConfigMap and loads credentials into the `board-credentials` Secret from `.env`. For hybrid, pass the VM's private IP as `--vm-ip`. |
| VM proxy, ports, native service startup, and bootstrap | [deploy/vm/](../deploy/vm/) | `nginx.conf` sets the browser-facing proxy. The two `.service` files set process arguments and environment. `install.sh` installs the VM setup and calls [vm_setup.py](../noticeboard/vm_setup.py) to initialize and verify MongoDB credentials. |
| Initialize a container database or import old SQLite data | [deploy/mongo/init.js](../deploy/mongo/init.js) and [noticeboard/import_sqlite.py](../noticeboard/import_sqlite.py) | `init.js` creates the application user on first initialization. The SQLite importer reads the source in read-only mode and uses stable IDs to make repeat imports safe. |
| Create local credentials or repeat the deployment checks | [scripts/init_env.py](../scripts/init_env.py) and [scripts/run_lab.py](../scripts/run_lab.py) | `init_env.py` fills missing keys in `.env`. `run_lab.py` runs the Docker, Kubernetes, and hybrid checks and saves the evidence JSON. |

For a small change, try editing the heading text in `index.html` or a card rule in `board.css`. An app launched from that source folder serves the modified static files on refresh. The VM installer copies source into `/opt/course-notice-board`. The container build copies source into `/app`, so refresh deployed containers by rebuilding the image and restarting the web workloads with that image. For Minikube, load the rebuilt image into the profile before rolling the web Pods.

When checking a running board, `/healthz` confirms that the Python HTTP server responds. `/readyz` also calls `NoticeStore.check()` to confirm that the web process can use MongoDB. A published notice's URL and response in the browser's Network tab let you follow the write and the subsequent feed reload.
