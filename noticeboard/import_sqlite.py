"""Import an earlier SQLite notice board into MongoDB without modifying the original."""

import argparse
import os
import re
import sqlite3
from contextlib import closing
from pathlib import Path

from .store import APP_USER, DATABASE, PUBLISHED, NoticeStore, mongo_client
from .vm_setup import read_env


def import_notices(source, origin, collection):
    added = 0
    with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as database:
        database.row_factory = sqlite3.Row
        for record in database.execute("SELECT id, course, title, body, created_at FROM notices ORDER BY id"):
            fields = dict(record)
            key = f"sqlite-{origin}-{fields.pop('id')}"
            document = {**fields, "type": "announcement", "due_date": "", "pinned": False, "state": PUBLISHED}
            result = collection.update_one({"_id": key}, {"$setOnInsert": document}, upsert=True)
            added += result.upserted_id is not None
    return added


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--origin", required=True, help="Stable label for the SQLite file, such as vm")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=27018)
    parser.add_argument("--env-file", type=Path, default=Path(".env"))
    args = parser.parse_args()
    if not args.source.is_file():
        parser.error("Select an existing SQLite file.")
    if not re.fullmatch(r"[a-z0-9-]{1,24}", args.origin):
        parser.error("Use a short origin label with lowercase letters, numbers, and hyphens.")
    password = os.environ.get("MONGO_APP_PASSWORD", "")
    if not password and args.env_file.is_file():
        password = read_env(args.env_file).get("MONGO_APP_PASSWORD", "")
    if len(password) < 16:
        parser.error("MONGO_APP_PASSWORD is missing from the credential file.")
    with mongo_client(args.host, args.port, username=APP_USER, password=password, authSource=DATABASE) as client:
        store = NoticeStore(client[DATABASE])
        store.prepare()
        count = import_notices(args.source, args.origin, store.collection)
    print(f"Imported {count} notices.")


if __name__ == "__main__":
    main()
