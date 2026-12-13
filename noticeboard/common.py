import hmac
import json
import os
import re
from datetime import date
from http.server import BaseHTTPRequestHandler


MAX_REQUEST_BYTES = 24 * 1024
COURSE_CODE = re.compile(r"[A-Z0-9][A-Z0-9 -]{0,15}")
NOTICE_TYPES = {"announcement", "lab", "deadline"}


def required_secret(name):
    value = os.environ.get(name, "")
    if len(value) < 16:
        raise SystemExit(f"Set {name} to a value of at least 16 characters.")
    return value


def matches_secret(supplied, expected):
    return hmac.compare_digest(supplied.encode("utf-8"), expected.encode("utf-8"))


def course_code(value):
    result = value.strip().upper()
    if not COURSE_CODE.fullmatch(result):
        raise ValueError("Enter a course code with up to 16 letters, numbers, spaces, or hyphens.")
    return result


def validate_notice(data):
    notice = {}
    for field, limit in (("course", 16), ("title", 100), ("body", 1400)):
        value = data.get(field)
        if not isinstance(value, str) or not 1 <= len(value.strip()) <= limit:
            label = "message" if field == "body" else field
            raise ValueError(f"Enter a {label} between 1 and {limit} characters.")
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            raise ValueError("Use valid text in the notice fields.") from None
        notice[field] = value.strip()

    notice["course"] = course_code(notice["course"])
    notice_type = data.get("type", "announcement")
    if not isinstance(notice_type, str) or notice_type not in NOTICE_TYPES:
        raise ValueError("Choose a notice type.")
    pinned = data.get("pinned", False)
    if not isinstance(pinned, bool):
        raise ValueError("The pin setting must be true or false.")

    due_date = data.get("due_date") or ""
    if not isinstance(due_date, str):
        raise ValueError("Enter a valid due date.")
    if due_date:
        try:
            due_date = date.fromisoformat(due_date).isoformat()
        except ValueError:
            raise ValueError("Enter a valid due date.") from None
    return {**notice, "type": notice_type, "pinned": pinned, "due_date": due_date}


class RequestHandler(BaseHTTPRequestHandler):
    timeout = 10

    def read_json(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            raise ValueError("Invalid request length.") from None
        if not 0 < length <= MAX_REQUEST_BYTES:
            raise ValueError("The request is empty or too large.")
        try:
            data = json.loads(self.rfile.read(length))
        except (ValueError, RecursionError):
            raise ValueError("The request must contain valid JSON.") from None
        if not isinstance(data, dict):
            raise ValueError("Send a JSON object.")
        return data

    def send_content(self, status, content_type, body):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
        )
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, status, body):
        encoded = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_content(status, "application/json; charset=utf-8", encoded)
