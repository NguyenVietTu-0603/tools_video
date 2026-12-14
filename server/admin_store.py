from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

import config

SESSION_HOURS = 12
PASSWORD_ITERATIONS = 310_000


def _db_path() -> Path:
    return config.DATA_DIR.parent / "admin.sqlite3"


@contextmanager
def _connect() -> Iterator[sqlite3.Connection]:
    path = _db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=15)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    try:
        with db:
            yield db
    finally:
        db.close()


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def initialize() -> None:
    with _connect() as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS admins (
                username TEXT PRIMARY KEY,
                salt TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                expires_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS provider_keys (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                api_key TEXT NOT NULL,
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS client_keys (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                key_hash TEXT NOT NULL UNIQUE,
                key_masked TEXT NOT NULL,
                provider_key_id INTEGER REFERENCES provider_keys(id),
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                last_used_at TEXT
            );
            CREATE TABLE IF NOT EXISTS usage (
                run_id TEXT NOT NULL,
                client_key_id INTEGER REFERENCES client_keys(id),
                provider_key_id INTEGER REFERENCES provider_keys(id),
                request_count INTEGER NOT NULL DEFAULT 0,
                response_count INTEGER NOT NULL DEFAULT 0,
                estimated_cost REAL NOT NULL DEFAULT 0,
                video_fee_vnd REAL NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (run_id, client_key_id, provider_key_id)
            );
            CREATE INDEX IF NOT EXISTS ix_usage_client ON usage(client_key_id);
            CREATE INDEX IF NOT EXISTS ix_usage_provider ON usage(provider_key_id);
            """
        )
        usage_columns = {row["name"] for row in db.execute("PRAGMA table_info(usage)")}
        if "video_fee_vnd" not in usage_columns:
            db.execute(
                "ALTER TABLE usage ADD COLUMN video_fee_vnd REAL NOT NULL DEFAULT 0"
            )
        if config.KLING_API_KEY.strip() and "..." not in config.KLING_API_KEY:
            db.execute(
                """INSERT INTO provider_keys(name, api_key, active, created_at)
                   SELECT 'Key API đã cấu hình', ?, 1, ?
                   WHERE NOT EXISTS (SELECT 1 FROM provider_keys)""",
                (config.KLING_API_KEY.strip(), _now()),
            )
        if (
            config.STUDIO_TOKEN.strip()
            and config.STUDIO_TOKEN.strip() != "doi-thanh-chuoi-bi-mat-dai"
        ):
            key_hash = _hash_token(config.STUDIO_TOKEN.strip())
            provider = db.execute(
                "SELECT id FROM provider_keys WHERE active = 1 ORDER BY id LIMIT 1"
            ).fetchone()
            db.execute(
                """INSERT OR IGNORE INTO client_keys
                   (name, key_hash, key_masked, provider_key_id, active, created_at)
                   VALUES ('Key client hiện tại', ?, ?, ?, 1, ?)""",
                (
                    key_hash,
                    config.mask(config.STUDIO_TOKEN.strip()),
                    provider["id"] if provider else None,
                    _now(),
                ),
            )
        db.commit()


def setup_needed() -> bool:
    with _connect() as db:
        return db.execute("SELECT 1 FROM admins LIMIT 1").fetchone() is None


def create_admin(username: str, password: str) -> None:
    salt = secrets.token_bytes(16)
    password_hash = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS
    )
    with _connect() as db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM admins LIMIT 1").fetchone():
            raise ValueError("Tài khoản quản trị đã được tạo")
        db.execute(
            "INSERT INTO admins(username, salt, password_hash, created_at) VALUES (?, ?, ?, ?)",
            (username, salt.hex(), password_hash.hex(), _now()),
        )


def verify_admin(username: str, password: str) -> bool:
    with _connect() as db:
        row = db.execute(
            "SELECT salt, password_hash FROM admins WHERE username = ?", (username,)
        ).fetchone()
    if not row:
        return False
    candidate = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), bytes.fromhex(row["salt"]), PASSWORD_ITERATIONS
    ).hex()
    return hmac.compare_digest(candidate, row["password_hash"])


def create_session() -> str:
    token = secrets.token_urlsafe(32)
    expires = (datetime.now(timezone.utc) + timedelta(hours=SESSION_HOURS)).isoformat(
        timespec="seconds"
    )
    with _connect() as db:
        db.execute("DELETE FROM sessions WHERE expires_at <= ?", (_now(),))
        db.execute(
            "INSERT INTO sessions(token_hash, expires_at) VALUES (?, ?)",
            (_hash_token(token), expires),
        )
    return token


def valid_session(token: str | None) -> bool:
    if not token:
        return False
    with _connect() as db:
        row = db.execute(
            "SELECT 1 FROM sessions WHERE token_hash = ? AND expires_at > ?",
            (_hash_token(token), _now()),
        ).fetchone()
    return row is not None


def delete_session(token: str | None) -> None:
    if token:
        with _connect() as db:
            db.execute("DELETE FROM sessions WHERE token_hash = ?", (_hash_token(token),))


def _client_view(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "keyMasked": row["key_masked"],
        "providerKeyId": row["provider_key_id"],
        "providerKeyName": row["provider_key_name"],
        "active": bool(row["active"]),
        "createdAt": row["created_at"],
        "lastUsedAt": row["last_used_at"],
        "requests": row["requests"] or 0,
        "responses": row["responses"] or 0,
        "videoFeeVnd": row["video_fee_vnd"] or 0,
    }


def list_client_keys() -> list[dict[str, Any]]:
    with _connect() as db:
        rows = db.execute(
            """SELECT c.*, p.name AS provider_key_name,
                      u.requests, u.responses, u.video_fee_vnd
               FROM client_keys c
               LEFT JOIN provider_keys p ON p.id = c.provider_key_id
               LEFT JOIN (
                   SELECT client_key_id, SUM(request_count) AS requests,
                          SUM(response_count) AS responses,
                          SUM(video_fee_vnd) AS video_fee_vnd
                   FROM usage GROUP BY client_key_id
               ) u ON u.client_key_id = c.id
               ORDER BY c.id DESC"""
        ).fetchall()
    return [_client_view(row) for row in rows]


def create_client_key(name: str, provider_key_id: int) -> tuple[dict[str, Any], str]:
    if not name.strip():
        raise ValueError("Tên key client không được để trống")
    token = "sk_client_" + secrets.token_urlsafe(32)
    with _connect() as db:
        provider = db.execute(
            "SELECT id FROM provider_keys WHERE id = ? AND active = 1", (provider_key_id,)
        ).fetchone()
        if not provider:
            raise ValueError("Hãy chọn một key API bên thứ ba đang hoạt động")
        cur = db.execute(
            """INSERT INTO client_keys
               (name, key_hash, key_masked, provider_key_id, active, created_at)
               VALUES (?, ?, ?, ?, 1, ?)""",
            (name, _hash_token(token), config.mask(token), provider_key_id, _now()),
        )
        key_id = cur.lastrowid
    return next(row for row in list_client_keys() if row["id"] == key_id), token


def update_client_key(
    key_id: int, *, name: str, provider_key_id: int | None, active: bool
) -> dict[str, Any] | None:
    if not name.strip():
        raise ValueError("Tên key client không được để trống")
    with _connect() as db:
        if provider_key_id is not None and not db.execute(
            "SELECT 1 FROM provider_keys WHERE id = ? AND active = 1", (provider_key_id,)
        ).fetchone():
            raise ValueError("Key API không tồn tại hoặc đã bị tắt")
        cur = db.execute(
            """UPDATE client_keys SET name = ?, provider_key_id = ?, active = ?
               WHERE id = ?""",
            (name, provider_key_id, int(active), key_id),
        )
        if not cur.rowcount:
            return None
    return next(row for row in list_client_keys() if row["id"] == key_id)


def list_provider_keys() -> list[dict[str, Any]]:
    with _connect() as db:
        rows = db.execute(
            """SELECT p.id, p.name, p.api_key, p.active, p.created_at,
                      (SELECT COUNT(*) FROM client_keys c
                       WHERE c.provider_key_id = p.id AND c.active = 1) AS client_count,
                      u.requests, u.responses, u.video_fee_vnd
               FROM provider_keys p
               LEFT JOIN (
                   SELECT provider_key_id, SUM(request_count) AS requests,
                          SUM(response_count) AS responses,
                          SUM(video_fee_vnd) AS video_fee_vnd
                   FROM usage GROUP BY provider_key_id
               ) u ON u.provider_key_id = p.id
               ORDER BY p.id DESC"""
        ).fetchall()
    return [
        {
            "id": row["id"],
            "name": row["name"],
            "keyMasked": config.mask(row["api_key"]),
            "active": bool(row["active"]),
            "createdAt": row["created_at"],
            "clientCount": row["client_count"],
            "requests": row["requests"] or 0,
            "responses": row["responses"] or 0,
            "videoFeeVnd": row["video_fee_vnd"] or 0,
        }
        for row in rows
    ]


def get_provider_secret(key_id: int) -> str | None:
    with _connect() as db:
        row = db.execute(
            "SELECT api_key FROM provider_keys WHERE id = ? AND active = 1", (key_id,)
        ).fetchone()
    return row["api_key"] if row else None


def has_active_provider() -> bool:
    with _connect() as db:
        return db.execute(
            "SELECT 1 FROM provider_keys WHERE active = 1 LIMIT 1"
        ).fetchone() is not None


def has_active_client() -> bool:
    with _connect() as db:
        return db.execute(
            "SELECT 1 FROM client_keys WHERE active = 1 LIMIT 1"
        ).fetchone() is not None


def create_provider_key(name: str, api_key: str) -> dict[str, Any]:
    if not name.strip():
        raise ValueError("Tên key API không được để trống")
    if not api_key.strip():
        raise ValueError("Key API không được để trống")
    with _connect() as db:
        cur = db.execute(
            "INSERT INTO provider_keys(name, api_key, active, created_at) VALUES (?, ?, 1, ?)",
            (name, api_key, _now()),
        )
        key_id = cur.lastrowid
    return next(row for row in list_provider_keys() if row["id"] == key_id)


def update_provider_key(
    key_id: int, *, name: str, api_key: str | None, active: bool
) -> dict[str, Any] | None:
    if not name.strip():
        raise ValueError("Tên key API không được để trống")
    if api_key is not None and not api_key.strip():
        api_key = None
    with _connect() as db:
        if api_key:
            cur = db.execute(
                "UPDATE provider_keys SET name = ?, api_key = ?, active = ? WHERE id = ?",
                (name, api_key, int(active), key_id),
            )
        else:
            cur = db.execute(
                "UPDATE provider_keys SET name = ?, active = ? WHERE id = ?",
                (name, int(active), key_id),
            )
        if not cur.rowcount:
            return None
        if not active:
            db.execute(
                "UPDATE client_keys SET provider_key_id = NULL WHERE provider_key_id = ?",
                (key_id,),
            )
    return next(row for row in list_provider_keys() if row["id"] == key_id)


def authenticate_client(token: str) -> dict[str, Any] | None:
    with _connect() as db:
        row = db.execute(
            """SELECT id, provider_key_id FROM client_keys
               WHERE key_hash = ? AND active = 1""",
            (_hash_token(token),),
        ).fetchone()
        if not row:
            return None
        db.execute("UPDATE client_keys SET last_used_at = ? WHERE id = ?", (_now(), row["id"]))
    return {"id": row["id"], "providerKeyId": row["provider_key_id"]}


def is_legacy_client(key_id: int) -> bool:
    with _connect() as db:
        row = db.execute("SELECT MIN(id) AS id FROM client_keys").fetchone()
    return row is not None and row["id"] == key_id


def record_usage(
    run_id: str,
    client_key_id: int,
    provider_key_id: int,
    *,
    requests: int = 0,
    responses: int = 0,
    video_fee_vnd: float = 0,
) -> None:
    with _connect() as db:
        db.execute(
            """INSERT INTO usage
               (run_id, client_key_id, provider_key_id, request_count,
                response_count, video_fee_vnd, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(run_id, client_key_id, provider_key_id) DO UPDATE SET
                 request_count = request_count + excluded.request_count,
                 response_count = response_count + excluded.response_count,
                 video_fee_vnd = video_fee_vnd + excluded.video_fee_vnd,
                 updated_at = excluded.updated_at""",
            (
                run_id, client_key_id, provider_key_id, requests, responses,
                video_fee_vnd, _now(),
            ),
        )


def get_usage(run_id: str) -> dict[str, Any]:
    with _connect() as db:
        row = db.execute(
            """SELECT SUM(request_count) AS requests, SUM(response_count) AS responses,
                      SUM(video_fee_vnd) AS video_fee_vnd
               FROM usage WHERE run_id = ?""",
            (run_id,),
        ).fetchone()
    if not row:
        return {"requests": 0, "responses": 0, "videoFeeVnd": 0}
    return {
        "requests": row["requests"] or 0,
        "responses": row["responses"] or 0,
        "videoFeeVnd": row["video_fee_vnd"] or 0,
    }


def list_runs_usage() -> dict[str, dict[str, Any]]:
    with _connect() as db:
        rows = db.execute(
            """SELECT run_id, SUM(request_count) AS requests,
                      SUM(response_count) AS responses,
                      SUM(video_fee_vnd) AS video_fee_vnd
               FROM usage GROUP BY run_id"""
        ).fetchall()
    return {
        row["run_id"]: {
            "requests": row["requests"] or 0,
            "responses": row["responses"] or 0,
            "videoFeeVnd": row["video_fee_vnd"] or 0,
        }
        for row in rows
    }


initialize()
