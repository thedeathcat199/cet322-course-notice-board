import os
import re
import socket
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from pymongo.errors import PyMongoError

from .common import NOTICE_TYPES, RequestHandler, course_code, matches_secret, required_secret, validate_notice
from .store import ARCHIVED, PUBLISHED, connect_store


STATIC_DIR = Path(__file__).with_name("static")
STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/static/board.css": ("board.css", "text/css; charset=utf-8"),
    "/static/board.js": ("board.js", "text/javascript; charset=utf-8"),
    "/static/night-city.png": ("night-city.png", "image/png"),
    "/static/icons.svg": ("icons.svg", "image/svg+xml"),
    "/static/jersey.woff2": ("jersey.woff2", "font/woff2"),
    "/static/dm-sans.woff2": ("dm-sans.woff2", "font/woff2"),
}
NOTICE_ROUTE = re.compile(r"/api/notices/([a-zA-Z0-9-]{1,60})")
DEMO_STUDENT = {"username": "student", "name": "Student", "role": "student"}


def notice_filters(query):
    params = parse_qs(query, keep_blank_values=True, max_num_fields=12)
    state = params.get("state", [PUBLISHED])[0]
    if state not in {PUBLISHED, ARCHIVED}:
        raise ValueError("Choose a valid notice view.")
    course = params.get("course", [""])[0]
    notice_type = params.get("type", [""])[0]
    if notice_type and notice_type not in NOTICE_TYPES:
        raise ValueError("Choose a valid notice type.")
    search = params.get("q", [""])[0].strip()
    if len(search) > 80:
        raise ValueError("Search with 80 characters or fewer.")
    return state, course_code(course) if course else "", notice_type, search


def handler_for(store, password, student_password, deployment):
    instance = socket.gethostname()

    class BoardHandler(RequestHandler):
        def authorized(self):
            return matches_secret(self.headers.get("X-Instructor-Password", ""), password)

        def student_authorized(self):
            return matches_secret(self.headers.get("X-Student-Password", ""), student_password)

        def viewer(self):
            if self.authorized():
                return {"role": "instructor", "name": "Instructor"}
            if self.student_authorized():
                return DEMO_STUDENT
            return {"role": "guest"}

        def forbid(self):
            self.send_json(403, {"error": "Enter the instructor password to manage notices."})

        def report_failure(self, error):
            if isinstance(error, ValueError):
                self.send_json(400, {"error": str(error)})
                return
            self.log_error("MongoDB is unavailable (%s).", type(error).__name__)
            self.send_json(503, {"error": "MongoDB is temporarily unavailable. Try again shortly."})

        def do_GET(self):
            route = self.path.partition("?")[0]
            if route in STATIC_FILES:
                filename, content_type = STATIC_FILES[route]
                self.send_content(200, content_type, (STATIC_DIR / filename).read_bytes())
                return
            if route == "/healthz":
                self.send_json(200, {"status": "ok", "instance": instance})
                return

            try:
                if route == "/readyz":
                    store.check()
                    self.send_json(200, {"status": "ready", "instance": instance})
                elif route == "/api/notices":
                    filters = notice_filters(urlsplit(self.path).query)
                    if filters[0] == ARCHIVED and not self.authorized():
                        self.forbid()
                        return
                    items = store.list(*filters)
                    self.send_json(200, {**items, "instance": instance, "deployment": deployment, "viewer": self.viewer()})
                else:
                    self.send_json(404, {"error": "Not found."})
            except (PyMongoError, ValueError) as error:
                self.report_failure(error)

        def do_POST(self):
            route = self.path.partition("?")[0]
            if route == "/api/student":
                self.sign_in_student()
                return
            if route not in {"/api/instructor", "/api/notices"}:
                self.send_json(404, {"error": "Not found."})
                return
            if not self.authorized():
                self.forbid()
                return
            if route == "/api/instructor":
                self.send_json(200, {"status": "authorized"})
                return
            try:
                notice = validate_notice(self.read_json())
                self.send_json(201, store.add(notice))
            except (PyMongoError, ValueError) as error:
                self.report_failure(error)

        def sign_in_student(self):
            try:
                username = self.read_json().get("username")
            except ValueError as error:
                self.report_failure(error)
                return
            valid_name = isinstance(username, str) and username.strip().lower() == DEMO_STUDENT["username"]
            if not valid_name or not self.student_authorized():
                self.send_json(403, {"error": "Check the student username and password."})
                return
            self.send_json(200, DEMO_STUDENT)

        def edit(self, state_change):
            match = NOTICE_ROUTE.fullmatch(self.path.partition("?")[0])
            if not match:
                self.send_json(404, {"error": "Not found."})
                return
            if not self.authorized():
                self.forbid()
                return
            try:
                data = self.read_json()
                if state_change:
                    state = data.get("state")
                    if state not in (PUBLISHED, ARCHIVED):
                        raise ValueError("Choose a published or archived state.")
                    changes = {"state": state}
                else:
                    changes = validate_notice(data)
                saved = store.update(match[1], changes)
                if saved is None:
                    self.send_json(404, {"error": "That notice could not be found."})
                else:
                    self.send_json(200, saved)
            except (PyMongoError, ValueError) as error:
                self.report_failure(error)

        def do_PUT(self):
            self.edit(state_change=False)

        def do_PATCH(self):
            self.edit(state_change=True)

    return BoardHandler


def main():
    password = required_secret("INSTRUCTOR_PASSWORD")
    student_password = required_secret("STUDENT_PASSWORD")
    deployment = os.environ.get("DEPLOYMENT_LABEL", "Local")
    host = os.environ.get("APP_BIND", "127.0.0.1")
    port = int(os.environ.get("APP_PORT", "8080"))
    handler = handler_for(connect_store(), password, student_password, deployment)
    with ThreadingHTTPServer((host, port), handler) as server:
        print(f"Course Notice Board listening on {host}:{port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
