import os
from pathlib import Path
from secrets import token_urlsafe


ROOT = Path(__file__).resolve().parents[1]
SECRET_NAMES = ("INSTRUCTOR_PASSWORD", "STUDENT_PASSWORD", "MONGO_ROOT_PASSWORD", "MONGO_APP_PASSWORD")


def read_credentials(path):
    values = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        key, equals, value = line.strip().partition("=")
        if equals and key in SECRET_NAMES:
            values[key] = value
    return values


def main():
    path = ROOT / ".env"
    exists = path.is_file()
    existing = read_credentials(path) if exists else {}
    missing = [key for key in SECRET_NAMES if key not in existing]
    if not missing:
        print("Using the existing .env credentials.")
        return
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as config:
        if exists and path.stat().st_size:
            config.write("\n")
        for key in missing:
            config.write(f"{key}={token_urlsafe(24)}\n")
    print("MongoDB, instructor, and demo student credentials are ready in .env.")


if __name__ == "__main__":
    main()
