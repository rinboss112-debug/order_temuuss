import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator

from app.models import ProcessingStatus


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class OrderRepository:
    def __init__(self, database_path: Path):
        self.database_path = database_path
        self._lock = threading.RLock()
        self.initialize()

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.database_path, timeout=30)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def initialize(self) -> None:
        with self.connection() as conn:
            conn.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS processed_orders (
                    unique_key TEXT PRIMARY KEY,
                    order_id TEXT NOT NULL,
                    shop_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    attempt_count INTEGER NOT NULL DEFAULT 0,
                    error_message TEXT,
                    payload_json TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS print_jobs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    unique_key TEXT NOT NULL,
                    label_hash TEXT NOT NULL,
                    label_path TEXT NOT NULL,
                    status TEXT NOT NULL,
                    printer_receipt TEXT,
                    error_message TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(unique_key, label_hash)
                );
                CREATE TABLE IF NOT EXISTS event_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_time TEXT NOT NULL,
                    unique_key TEXT,
                    order_id TEXT,
                    sku TEXT,
                    event_type TEXT NOT NULL,
                    message TEXT,
                    details_json TEXT
                );
            """)

    def claim(self, unique_key: str, order_id: str, shop_id: str, payload: dict,
              max_attempts: int = 3, stale_seconds: int = 900) -> str:
        """Atomically claims an order and caps automatic retries."""
        now = utc_now()
        with self._lock, self.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT status, attempt_count, updated_at FROM processed_orders WHERE unique_key = ?",
                (unique_key,),
            ).fetchone()
            if row:
                if row["status"] == ProcessingStatus.DONE:
                    return "SKIP_DONE"
                if row["status"] == ProcessingStatus.REVIEW:
                    return "SKIP_REVIEW"
                if row["status"] == ProcessingStatus.PROCESSING:
                    updated_at = datetime.fromisoformat(row["updated_at"])
                    if updated_at > datetime.now(timezone.utc) - timedelta(seconds=stale_seconds):
                        return "BUSY"
                if row["attempt_count"] >= max_attempts:
                    return "RETRY_EXHAUSTED"
                conn.execute(
                    """UPDATE processed_orders SET status=?, attempt_count=attempt_count+1,
                       error_message=NULL, payload_json=?, updated_at=? WHERE unique_key=?""",
                    (ProcessingStatus.PROCESSING, json.dumps(payload), now, unique_key),
                )
            else:
                conn.execute(
                    """INSERT INTO processed_orders
                       (unique_key, order_id, shop_id, status, attempt_count, payload_json, created_at, updated_at)
                       VALUES (?, ?, ?, ?, 1, ?, ?, ?)""",
                    (unique_key, order_id, shop_id, ProcessingStatus.PROCESSING, json.dumps(payload), now, now),
                )
            return "CLAIMED"

    def allow_manual_retry(self, unique_key: str) -> bool:
        """Releases REVIEW/ERROR for another run without touching print-job safeguards."""
        with self.connection() as conn:
            cursor = conn.execute(
                """UPDATE processed_orders SET status=?, attempt_count=0, error_message=NULL, updated_at=?
                   WHERE unique_key=? AND status IN (?, ?)""",
                (ProcessingStatus.ERROR, utc_now(), unique_key,
                 ProcessingStatus.REVIEW, ProcessingStatus.ERROR),
            )
            return cursor.rowcount == 1

    def set_status(self, unique_key: str, status: ProcessingStatus, error_message: str | None = None) -> None:
        with self.connection() as conn:
            conn.execute(
                "UPDATE processed_orders SET status=?, error_message=?, updated_at=? WHERE unique_key=?",
                (status, error_message, utc_now(), unique_key),
            )

    def get_print_job(self, unique_key: str, label_hash: str) -> dict | None:
        with self.connection() as conn:
            row = conn.execute(
                "SELECT * FROM print_jobs WHERE unique_key=? AND label_hash=?", (unique_key, label_hash)
            ).fetchone()
            return dict(row) if row else None

    def create_print_job(self, unique_key: str, label_hash: str, label_path: str) -> bool:
        try:
            with self.connection() as conn:
                conn.execute(
                    """INSERT INTO print_jobs
                       (unique_key, label_hash, label_path, status, created_at, updated_at)
                       VALUES (?, ?, ?, 'CREATED', ?, ?)""",
                    (unique_key, label_hash, label_path, utc_now(), utc_now()),
                )
            return True
        except sqlite3.IntegrityError:
            return False

    def update_print_job(self, unique_key: str, label_hash: str, status: str,
                         receipt: str | None = None, error: str | None = None) -> None:
        with self.connection() as conn:
            conn.execute(
                """UPDATE print_jobs SET status=?, printer_receipt=?, error_message=?, updated_at=?
                   WHERE unique_key=? AND label_hash=?""",
                (status, receipt, error, utc_now(), unique_key, label_hash),
            )

    def log(self, event_type: str, message: str, unique_key: str | None = None,
            order_id: str | None = None, sku: str | None = None, details: dict | None = None) -> None:
        with self.connection() as conn:
            conn.execute(
                """INSERT INTO event_logs
                   (event_time, unique_key, order_id, sku, event_type, message, details_json)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (utc_now(), unique_key, order_id, sku, event_type, message, json.dumps(details or {})),
            )

    def list_orders(self, limit: int = 100) -> list[dict]:
        with self.connection() as conn:
            return [dict(row) for row in conn.execute(
                "SELECT * FROM processed_orders ORDER BY updated_at DESC LIMIT ?", (limit,)
            ).fetchall()]

    def list_events(self, limit: int = 200, unique_key: str | None = None) -> list[dict]:
        with self.connection() as conn:
            if unique_key:
                rows = conn.execute(
                    "SELECT * FROM event_logs WHERE unique_key=? ORDER BY id DESC LIMIT ?",
                    (unique_key, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM event_logs ORDER BY id DESC LIMIT ?", (limit,)
                ).fetchall()
            return [dict(row) for row in rows]
