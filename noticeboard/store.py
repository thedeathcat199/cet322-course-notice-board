import os
import re
from datetime import datetime, timezone
from threading import Lock

from bson import ObjectId
from pymongo import ASCENDING, DESCENDING, MongoClient, ReturnDocument
from pymongo.errors import DuplicateKeyError

from .common import required_secret


DATABASE = "noticeboard"
APP_USER = "noticeboard"
PUBLISHED = "published"
ARCHIVED = "archived"
NOTICE_ORDER = [("pinned", DESCENDING), ("created_at", DESCENDING), ("_id", DESCENDING)]
DEMO_NOTICES = (
    {
        "_id": "sample-1", "course": "CET322", "type": "announcement", "pinned": True,
        "title": "Cloud project checkpoint",
        "body": "Bring the running board, the Docker container status, and a notice that survives a restart. Synthetic course example.",
    },
    {
        "_id": "sample-2", "course": "CET322", "type": "lab", "pinned": False,
        "title": "Kubernetes scaling rehearsal",
        "body": "Start with two ready web Pods, delete one to watch its replacement, then scale the Deployment to four.",
    },
    {
        "_id": "sample-3", "course": "CET365", "type": "deadline", "pinned": False,
        "title": "VM network notes",
        "body": "For the practice submission, record the guest IP, network type, and how the host reaches the web service.",
    },
)


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def mongo_client(host, port, **credentials):
    return MongoClient(
        host, port, directConnection=True, connect=False, serverSelectionTimeoutMS=3000,
        connectTimeoutMS=3000, socketTimeoutMS=5000, **credentials,
    )


def connect_store():
    client = mongo_client(
        os.environ.get("MONGO_HOST", "127.0.0.1"),
        int(os.environ.get("MONGO_PORT", "27017")),
        username=APP_USER,
        password=required_secret("MONGO_APP_PASSWORD"),
        authSource=DATABASE,
    )
    return NoticeStore(client[DATABASE])


def public_notice(document):
    result = dict(document)
    result["id"] = str(result.pop("_id"))
    return result


def record_id(value):
    return ObjectId(value) if ObjectId.is_valid(value) else value


class NoticeStore:
    def __init__(self, database):
        self.collection = database.notices
        self.prepared = False
        self.lock = Lock()

    def prepare(self):
        if self.prepared:
            return
        with self.lock:
            if self.prepared:
                return
            self.collection.create_index([("state", ASCENDING), *NOTICE_ORDER])
            self.collection.create_index(
                [("state", ASCENDING), ("course", ASCENDING), ("type", ASCENDING), *NOTICE_ORDER]
            )
            now = timestamp()
            for example in DEMO_NOTICES:
                try:
                    self.collection.update_one(
                        {"_id": example["_id"]},
                        {"$setOnInsert": {**example, "state": PUBLISHED, "due_date": "", "created_at": now}},
                        upsert=True,
                    )
                except DuplicateKeyError:
                    # A web replica created the same demo record during startup.
                    pass
            self.prepared = True

    def check(self):
        self.prepare()
        self.collection.find_one({}, projection={"_id": 1}, max_time_ms=3000)

    def list(self, state, course="", notice_type="", search=""):
        self.prepare()
        query = {"state": state}
        if course:
            query["course"] = course
        if notice_type:
            query["type"] = notice_type
        if search:
            term = {"$regex": re.escape(search), "$options": "i"}
            query["$or"] = [{"title": term}, {"body": term}]
        notices = self.collection.find(query, sort=NOTICE_ORDER, limit=100, max_time_ms=4000)
        return {
            "notices": [public_notice(notice) for notice in notices],
            "courses": sorted(self.collection.distinct("course", {"state": state})),
        }

    def add(self, fields):
        self.prepare()
        document = {**fields, "state": PUBLISHED, "created_at": timestamp()}
        self.collection.insert_one(document)
        return public_notice(document)

    def update(self, key, changes):
        self.prepare()
        saved = self.collection.find_one_and_update(
            {"_id": record_id(key)},
            {"$set": {**changes, "updated_at": timestamp()}},
            return_document=ReturnDocument.AFTER,
        )
        return public_notice(saved) if saved is not None else None
