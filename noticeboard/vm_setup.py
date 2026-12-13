"""Initialize the native, authenticated MongoDB instance on the Ubuntu VM."""

import argparse
import os
from pathlib import Path
from time import monotonic, sleep

from pymongo.errors import OperationFailure, PyMongoError

from .store import APP_USER, DATABASE, mongo_client


def read_env(path):
    values = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    return values


def bootstrap(credentials, port):
    host = "127.0.0.1"
    root_password = credentials["MONGO_ROOT_PASSWORD"]
    app_password = credentials["MONGO_APP_PASSWORD"]
    admin_credentials = {"username": "root", "password": root_password, "authSource": "admin"}
    deadline = monotonic() + 35
    with mongo_client(host, port) as local:
        while True:
            try:
                local.admin.command("ping")
                break
            except PyMongoError:
                if monotonic() >= deadline:
                    raise RuntimeError("MongoDB did not start on the VM.") from None
                sleep(.5)
        try:
            with mongo_client(host, port, **admin_credentials) as existing:
                existing.admin.command("ping")
        except OperationFailure as error:
            if error.code != 18:
                raise
            try:
                local.admin.command("createUser", "root", pwd=root_password, roles=["root"])
            except OperationFailure:
                raise RuntimeError("The VM MongoDB administrator password does not match its data directory.") from None
        with mongo_client(host, port, **admin_credentials) as admin:
            database = admin[DATABASE]
            if not database.command("usersInfo", APP_USER)["users"]:
                database.command("createUser", APP_USER, pwd=app_password, roles=[{"role": "readWrite", "db": DATABASE}])

    with mongo_client(host, port, username=APP_USER, password=app_password, authSource=DATABASE) as app:
        try:
            app[DATABASE].notices.find_one({}, projection={"_id": 1})
        except OperationFailure:
            raise RuntimeError("The VM MongoDB application password does not match its data directory.") from None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--credentials", type=Path, required=True)
    parser.add_argument("--web-env", type=Path, required=True)
    parser.add_argument("--project-env", type=Path)
    parser.add_argument("--port", type=int, default=27018)
    options = parser.parse_args()
    credentials = read_env(options.credentials)
    student_added = "STUDENT_PASSWORD" not in credentials and options.project_env and options.project_env.is_file()
    if student_added:
        credentials["STUDENT_PASSWORD"] = read_env(options.project_env).get("STUDENT_PASSWORD", "")
    for key in ("INSTRUCTOR_PASSWORD", "STUDENT_PASSWORD", "MONGO_ROOT_PASSWORD", "MONGO_APP_PASSWORD"):
        if len(credentials.get(key, "")) < 16:
            parser.error(f"Set {key} in the project or VM credential file.")
    try:
        bootstrap(credentials, options.port)
    except (PyMongoError, RuntimeError) as error:
        parser.exit(1, f"MongoDB setup failed: {error}\n")
    if student_added:
        with options.credentials.open("a", encoding="utf-8") as config:
            config.write(f"\nSTUDENT_PASSWORD={credentials['STUDENT_PASSWORD']}\n")
    fd = os.open(options.web_env, os.O_WRONLY | os.O_TRUNC | os.O_CREAT, 0o640)
    with os.fdopen(fd, "w", encoding="utf-8") as config:
        for key in ("INSTRUCTOR_PASSWORD", "STUDENT_PASSWORD", "MONGO_APP_PASSWORD"):
            config.write(f"{key}={credentials[key]}\n")
    print("The VM MongoDB application user is ready.")


if __name__ == "__main__":
    main()
