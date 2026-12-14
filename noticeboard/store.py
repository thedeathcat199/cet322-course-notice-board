import os
import re
from datetime import datetime, timedelta, timezone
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


def starter_notices(now):
    """Date the initial course material once, when the board is first opened."""
    def notice(key, course, kind, title, body, *, days_ago, pinned=False, due_in=None):
        return {
            "_id": key, "course": course, "type": kind,
            "title": title, "body": body, "pinned": pinned, "state": PUBLISHED,
            "created_at": (now - timedelta(days=days_ago)).isoformat(timespec="milliseconds"),
            "due_date": (now.date() + timedelta(days=due_in)).isoformat() if due_in is not None else "",
        }

    demo_day = (now.date() + timedelta(days=2)).strftime("%A")
    yield notice(
        "cloud-demos", "CET322", "announcement", "Cloud project demos",
        f"We’ll start on {demo_day} at 10 am in Lab 3. Each team has eight minutes. Have your VMs running before I call your group.",
        days_ago=0, pinned=True,
    )
    yield notice(
        "routing-lab", "CET365", "lab", "Routing lab moved to B12",
        "Meet me in B12 for our next lab. Bring your Packet Tracer file from last week. We’ll use it to set up static routes.",
        days_ago=1, pinned=True,
    )
    yield notice(
        "database-submission", "CET310", "deadline", "Submit your ER diagram",
        "Upload one PDF per pair by 11:59 pm. Mark the primary keys and show the cardinality at both ends of each relationship.",
        days_ago=1, due_in=3,
    )
    yield notice(
        "pods-lab", "CET322", "lab", "Kubernetes lab checklist",
        "Start Minikube before class and check that your node is Ready. We’ll delete a web Pod together and watch its replacement start.",
        days_ago=2,
    )
    yield notice(
        "sql-help", "CET310", "announcement", "Extra office hours for SQL",
        "I’ll be in room C204 on Tuesday from 1 to 3 pm. Bring a query you’ve tried and the result you expected. No appointment needed.",
        days_ago=2,
    )
    yield notice(
        "subnetting-sheet", "CET365", "deadline", "Subnetting worksheet",
        "Hand in questions 1–6 on the course portal by 6 pm. Show how you found the network and broadcast addresses for each subnet.",
        days_ago=3, due_in=2,
    )
    yield notice(
        "cloud-report", "CET322", "deadline", "Final deployment report",
        "One team member should submit the report and source ZIP by 5 pm. Include your hybrid diagram and timing table. Leave passwords out of screenshots.",
        days_ago=4, due_in=6,
    )
    yield notice(
        "network-quiz", "CET365", "announcement", "Quiz 2 review session",
        "We’ll spend the first 20 minutes of Thursday’s lecture on the DNS and DHCP questions. Bring your marked quiz so we can compare answers.",
        days_ago=5,
    )
    yield notice(
        "sql-joins", "CET310", "lab", "Working with SQL joins",
        "Download the bookstore database from Week 8 and import it before class. Check that you can list the books without a matching sale.",
        days_ago=6,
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
            for example in starter_notices(datetime.now(timezone.utc)):
                try:
                    self.collection.update_one(
                        {"_id": example["_id"]},
                        {"$setOnInsert": example},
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
