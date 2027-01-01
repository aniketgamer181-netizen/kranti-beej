"""Automated Database Backup & Secure Restore Service for KRANTI BEEJ."""
import asyncio
import hashlib
import json
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from app.config import BASE_DIR, settings
from app.database import db_manager, utc_now_iso

logger = logging.getLogger("kranti_beej.backup")

BACKUP_DIR = BASE_DIR / "backups"
BACKUP_DIR.mkdir(parents=True, exist_ok=True)

BACKUP_COLLECTIONS = [
    "shop_info",
    "categories",
    "products",
    "orders",
    "offers",
    "banners",
    "reviews",
    "enquiries",
    "newsletter",
    "users",
]


async def create_backup(trigger: str = "manual", created_by: str = "system") -> Dict[str, Any]:
    """Create a complete JSON snapshot of all store collections with SHA-256 checksum."""
    backup_id = f"kb-backup-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
    snapshot: Dict[str, Any] = {
        "backup_id": backup_id,
        "created_at": utc_now_iso(),
        "db_mode": db_manager.mode,
        "collections": {},
    }

    counts: Dict[str, int] = {}
    for col_name in BACKUP_COLLECTIONS:
        docs = await db_manager.db[col_name].find({}).to_list(10000)
        snapshot["collections"][col_name] = docs
        counts[col_name] = len(docs)

    raw_bytes = json.dumps(snapshot, ensure_ascii=False, indent=2).encode("utf-8")
    checksum = hashlib.sha256(raw_bytes).hexdigest()
    filename = f"{backup_id}.json"
    file_path = BACKUP_DIR / filename
    file_path.write_bytes(raw_bytes)

    record = {
        "_id": backup_id,
        "backup_id": backup_id,
        "filename": filename,
        "size_bytes": len(raw_bytes),
        "checksum_sha256": checksum,
        "trigger": trigger,
        "created_by": created_by,
        "status": "completed",
        "collection_counts": counts,
        "created_at": snapshot["created_at"],
    }
    await db_manager.db["backup_history"].insert_one(record)
    return record


async def list_backups() -> List[Dict[str, Any]]:
    docs = await db_manager.db["backup_history"].find({}).sort("created_at", -1).to_list(50)
    result = []
    for d in docs:
        item = dict(d)
        item["id"] = item.pop("_id", item.get("backup_id"))
        item["file_exists"] = (BACKUP_DIR / item.get("filename", "")).exists()
        result.append(item)
    return result


async def restore_backup(backup_id: str, restored_by: str = "admin") -> Dict[str, Any]:
    """Safely restore database from a verified backup snapshot after creating a pre-restore safety backup."""
    rec = await db_manager.db["backup_history"].find_one({"backup_id": backup_id})
    if not rec:
        raise ValueError("Backup record not found.")

    file_path = BACKUP_DIR / rec["filename"]
    if not file_path.exists():
        raise ValueError("Backup file is missing on disk.")

    raw_bytes = file_path.read_bytes()
    actual_hash = hashlib.sha256(raw_bytes).hexdigest()
    if rec.get("checksum_sha256") and actual_hash != rec["checksum_sha256"]:
        raise ValueError("Backup integrity check failed (SHA-256 mismatch). Restore aborted.")

    # Create pre-restore safety snapshot first
    safety = await create_backup(trigger="pre_restore_safety", created_by=restored_by)

    snapshot = json.loads(raw_bytes.decode("utf-8"))
    collections_data = snapshot.get("collections") or {}
    restored_counts: Dict[str, int] = {}

    for col_name in BACKUP_COLLECTIONS:
        if col_name not in collections_data:
            continue
        docs = collections_data[col_name]
        # Clear existing docs cleanly
        existing = await db_manager.db[col_name].find({}).to_list(10000)
        for ex in existing:
            await db_manager.db[col_name].delete_one({"_id": ex["_id"]})
        if docs:
            await db_manager.db[col_name].insert_many(docs)
        restored_counts[col_name] = len(docs)

    return {
        "restored_backup_id": backup_id,
        "safety_backup_id": safety["backup_id"],
        "restored_counts": restored_counts,
        "restored_at": utc_now_iso(),
    }


async def backup_scheduler_loop():
    """Background loop for scheduled automated backups (configurable interval in shop_info or .env)."""
    while True:
        try:
            shop = await db_manager.db["shop_info"].find_one({"_id": "primary"}) or {}
            interval_hours = int(shop.get("backup_interval_hours", settings.BACKUP_INTERVAL_HOURS))
            if interval_hours > 0:
                await asyncio.sleep(interval_hours * 3600)
                await create_backup(trigger="scheduled", created_by="scheduler")
                logger.info("Automated scheduled backup completed.")
            else:
                await asyncio.sleep(3600)
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.warning("Scheduled backup loop error: %s", exc)
            await asyncio.sleep(1800)
