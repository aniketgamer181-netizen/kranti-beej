"""Verified Backup, Idempotent Migration to MongoDB Atlas, and CRUD Verification Script.

Usage:
  1) Backup only (before editing .env):
       python scripts/migrate_to_atlas.py --backup-only

  2) Full migration + ping + CRUD verification (after setting MONGODB_URI in .env):
       python scripts/migrate_to_atlas.py

Security:
  - Reads MONGODB_URI and MONGODB_DB_NAME exclusively from .env / environment variables.
  - Never prints or logs database credentials.
  - Uses $setOnInsert upsert by _id so re-running NEVER creates duplicate records.
"""
import argparse
import hashlib
import json
import os
import sys
import urllib.parse
import uuid
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv
from pymongo import MongoClient, UpdateOne

try:
    import certifi
except ImportError:
    certifi = None

BASE_DIR = Path(__file__).resolve().parent.parent
LOCAL_DB_PATH = BASE_DIR / "data" / "local_db.json"
BACKUP_DIR = BASE_DIR / "backups"
BACKUP_DIR.mkdir(parents=True, exist_ok=True)


def safe_target(uri: str) -> str:
    p = urllib.parse.urlparse(uri)
    return f"{p.scheme}://{p.hostname or 'unknown'}"


def create_verified_backup() -> Path:
    if not LOCAL_DB_PATH.exists():
        raise FileNotFoundError(f"Source file not found: {LOCAL_DB_PATH}")

    raw = LOCAL_DB_PATH.read_bytes()
    src_hash = hashlib.sha256(raw).hexdigest()
    # Validate JSON structure before backing up
    parsed = json.loads(raw.decode("utf-8"))

    ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    backup_path = BACKUP_DIR / f"pre_atlas_migration_{ts}.json"
    backup_path.write_bytes(raw)

    # Verify byte-for-byte SHA-256 match
    written_hash = hashlib.sha256(backup_path.read_bytes()).hexdigest()
    if written_hash != src_hash:
        raise RuntimeError("Backup SHA-256 verification failed!")

    meta_path = BACKUP_DIR / f"pre_atlas_migration_{ts}.sha256"
    meta_path.write_text(f"{written_hash}  {backup_path.name}\n", encoding="utf-8")

    counts = {k: len(v) for k, v in parsed.items() if isinstance(v, list)}
    print(f"[BACKUP VERIFIED] {backup_path}")
    print(f"[BACKUP SHA-256]  {written_hash}")
    print(f"[LOCAL COUNTS]    {counts}")
    return backup_path


def connect_atlas(uri: str, db_name: str):
    if not uri or "<username>" in uri or "<password>" in uri or "<cluster>" in uri:
        raise ValueError(
            "MONGODB_URI in .env still contains placeholder text or is empty. "
            "Please enter your real MongoDB Atlas connection string in .env first."
        )
    kwargs = {"serverSelectionTimeoutMS": 10000, "connectTimeoutMS": 10000, "retryWrites": True}
    if uri.startswith("mongodb+srv://") and certifi is not None:
        kwargs["tlsCAFile"] = certifi.where()

    client = MongoClient(uri, **kwargs)
    client.admin.command("ping")
    print(f"[PING OK] Connected to MongoDB ({safe_target(uri)} / db={db_name})")
    return client, client[db_name]


def migrate_collections(db) -> dict:
    data = json.loads(LOCAL_DB_PATH.read_text(encoding="utf-8"))
    summary = {}
    for col_name, docs in data.items():
        if not isinstance(docs, list):
            continue
        col = db[col_name]
        ops = []
        for doc in docs:
            if not isinstance(doc, dict) or "_id" not in doc:
                continue
            ops.append(UpdateOne({"_id": doc["_id"]}, {"$setOnInsert": doc}, upsert=True))
        if ops:
            res = col.bulk_write(ops, ordered=False)
            inserted = res.upserted_count
            skipped = len(ops) - inserted
        else:
            inserted = 0
            skipped = 0
        total_now = col.count_documents({})
        summary[col_name] = {"inserted": inserted, "already_existed": skipped, "atlas_total": total_now}
        print(f"  - {col_name:16s}: inserted={inserted}, skipped_existing={skipped}, atlas_total={total_now}")
    return summary


def verify_crud(db):
    """Run live Create/Read/Update/Delete checks on products, users, orders, and reviews, then clean up."""
    print("\n[CRUD CHECK] Testing Create, Read, Update, Delete on MongoDB Atlas...")
    tag = f"atlas_crud_test_{uuid.uuid4().hex[:8]}"

    # 1. Products CRUD
    pcol = db["products"]
    pcol.insert_one({"_id": tag, "slug": tag, "name_en": "Atlas CRUD Product", "price": 100, "stock": 5, "is_active": False})
    assert pcol.find_one({"_id": tag})["price"] == 100
    pcol.update_one({"_id": tag}, {"$set": {"price": 125}})
    assert pcol.find_one({"_id": tag})["price"] == 125
    pcol.delete_one({"_id": tag})
    assert pcol.find_one({"_id": tag}) is None
    print("  [PASS] products CRUD")

    # 2. Users CRUD
    ucol = db["users"]
    ucol.insert_one({"_id": tag, "email": f"{tag}@example.com", "name": "Atlas CRUD User", "role": "customer"})
    assert ucol.find_one({"_id": tag})["name"] == "Atlas CRUD User"
    ucol.update_one({"_id": tag}, {"$set": {"name": "Atlas CRUD Updated"}})
    assert ucol.find_one({"_id": tag})["name"] == "Atlas CRUD Updated"
    ucol.delete_one({"_id": tag})
    assert ucol.find_one({"_id": tag}) is None
    print("  [PASS] users CRUD")

    # 3. Orders CRUD
    ocol = db["orders"]
    ocol.insert_one({"_id": tag, "order_code": tag.upper(), "customer_name": "CRUD Farmer", "status": "pending_acceptance"})
    assert ocol.find_one({"_id": tag})["status"] == "pending_acceptance"
    ocol.update_one({"_id": tag}, {"$set": {"status": "accepted"}})
    assert ocol.find_one({"_id": tag})["status"] == "accepted"
    ocol.delete_one({"_id": tag})
    assert ocol.find_one({"_id": tag}) is None
    print("  [PASS] orders CRUD")

    # 4. Reviews CRUD
    rcol = db["reviews"]
    rcol.insert_one({"_id": tag, "customer_name": "CRUD Farmer", "rating": 5, "status": "pending"})
    assert rcol.find_one({"_id": tag})["status"] == "pending"
    rcol.update_one({"_id": tag}, {"$set": {"status": "approved"}})
    assert rcol.find_one({"_id": tag})["status"] == "approved"
    rcol.delete_one({"_id": tag})
    assert rcol.find_one({"_id": tag}) is None
    print("  [PASS] reviews CRUD")


def main():
    parser = argparse.ArgumentParser(description="Backup and migrate KRANTI BEEJ local_db.json to MongoDB Atlas.")
    parser.add_argument("--backup-only", action="store_true", help="Only create and verify backup of data/local_db.json.")
    args = parser.parse_args()

    load_dotenv(BASE_DIR / ".env")
    create_verified_backup()
    if args.backup_only:
        return

    uri = os.getenv("MONGODB_URI", "").strip()
    db_name = os.getenv("MONGODB_DB_NAME", "kranti_beej").strip() or "kranti_beej"

    client, db = connect_atlas(uri, db_name)
    try:
        print("\n[MIGRATION] Migrating collections idempotently (no duplicates)...")
        migrate_collections(db)
        verify_crud(db)
        print("\n[SUCCESS] MongoDB Atlas migration & CRUD verification complete!")
    finally:
        client.close()


if __name__ == "__main__":
    main()
