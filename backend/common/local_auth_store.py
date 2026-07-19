"""Local fallback store for auth users.

This keeps registration and login consistent when the primary database is
unavailable, so newly created accounts remain usable during local development.
"""

from __future__ import annotations

import json
import os
import uuid
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Any

from backend.common.permissions import normalize_role_name
from backend.common.security import hash_password
from backend.models.schemas import RoleRead

DEFAULT_ROLE_IDS = {
    "admin": uuid.UUID("00000000-0000-0000-0000-000000000101"),
    "operator": uuid.UUID("00000000-0000-0000-0000-000000000102"),
    "viewer": uuid.UUID("00000000-0000-0000-0000-000000000103"),
}

_STORE_LOCK = Lock()
_RESOLVED_STORE_PATH: Path | None = None


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _store_path() -> Path:
    global _RESOLVED_STORE_PATH
    if _RESOLVED_STORE_PATH is not None:
        return _RESOLVED_STORE_PATH
    raw_path = os.getenv("LOCAL_AUTH_STORE_PATH")
    if raw_path:
        return Path(raw_path)
    return Path.cwd() / "runtime" / "auth" / "users.json"


def _safe_fallback_path() -> Path:
    return Path(tempfile.gettempdir()) / "dataagent" / "runtime" / "auth" / "users.json"


def _parse_datetime(value: Any) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value))


def _build_default_store() -> dict[str, Any]:
    return {"version": 1, "users": []}


def _admin_username() -> str:
    return os.getenv("ADMIN_USERNAME", "admin")


def _admin_password() -> str:
    return os.getenv("ADMIN_PASSWORD", "admin123")


def _admin_user_id() -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"dataagent.local.admin.{_admin_username().lower()}")


def _role_id_for_name(role_name: str) -> uuid.UUID:
    normalized_role = normalize_role_name(role_name)
    return DEFAULT_ROLE_IDS.get(normalized_role, uuid.uuid5(uuid.NAMESPACE_URL, f"dataagent.role.{normalized_role}"))


def build_role_read(role_name: str) -> RoleRead:
    normalized_role = normalize_role_name(role_name)
    now = _now()
    return RoleRead(
        id=_role_id_for_name(normalized_role),
        name=normalized_role,
        description=f"{normalized_role.title()} role",
        is_active=True,
        created_at=now,
        updated_at=now,
    )


@dataclass(slots=True)
class LocalAuthUser:
    id: uuid.UUID
    username: str
    password_hash: str
    role: str
    display_name: str | None
    is_active: bool
    last_login_at: datetime | None
    created_at: datetime
    updated_at: datetime

    def to_mapping(self) -> dict[str, Any]:
        return {
            "id": str(self.id),
            "username": self.username,
            "password_hash": self.password_hash,
            "role": normalize_role_name(self.role),
            "display_name": self.display_name,
            "is_active": self.is_active,
            "last_login_at": self.last_login_at.isoformat() if self.last_login_at else None,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }

    @classmethod
    def from_mapping(cls, payload: dict[str, Any]) -> "LocalAuthUser":
        return cls(
            id=uuid.UUID(str(payload["id"])),
            username=str(payload["username"]),
            password_hash=str(payload["password_hash"]),
            role=normalize_role_name(str(payload.get("role") or "viewer")),
            display_name=payload.get("display_name"),
            is_active=bool(payload.get("is_active", True)),
            last_login_at=_parse_datetime(payload.get("last_login_at")),
            created_at=_parse_datetime(payload.get("created_at")) or _now(),
            updated_at=_parse_datetime(payload.get("updated_at")) or _now(),
        )


def _load_store_locked() -> dict[str, Any]:
    path = _store_path()
    fallback = _safe_fallback_path()

    def _read_store(candidate: Path) -> dict[str, Any] | None:
        if not candidate.exists():
            return None
        try:
            raw_store = json.loads(candidate.read_text(encoding="utf-8"))
        except Exception:
            return None
        if isinstance(raw_store, list):
            return {"version": 1, "users": raw_store}
        if isinstance(raw_store, dict):
            return dict(raw_store)
        return None

    for candidate in (path, fallback):
        store = _read_store(candidate)
        if store is not None:
            users = store.get("users")
            if not isinstance(users, list):
                users = []
                store["users"] = users
            if _ensure_admin_seed(store):
                _write_store_locked(store)
            return store

    store = _build_default_store()
    store["users"].append(_admin_seed().to_mapping())
    _write_store_locked(store)
    return store




def _write_store_locked(store: dict[str, Any]) -> None:
    global _RESOLVED_STORE_PATH
    path = _store_path()
    payload = json.dumps(store, ensure_ascii=False, indent=2)

    def _write(target_path: Path) -> None:
        target_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = target_path.with_name(f"{target_path.name}.tmp")
        tmp_path.write_text(payload, encoding="utf-8")
        tmp_path.replace(target_path)

    fallback_path = _safe_fallback_path()
    for candidate in (path, fallback_path):
        try:
            _write(candidate)
            _RESOLVED_STORE_PATH = candidate
            return
        except PermissionError:
            continue
    raise PermissionError(f"Unable to persist auth store to {path} or {fallback_path}")


def _ensure_admin_seed(store: dict[str, Any]) -> bool:
    users = store.setdefault("users", [])
    admin_username = _admin_username()
    if any(str(user.get("username")) == admin_username for user in users):
        return False
    users.append(_admin_seed().to_mapping())
    return True


def _admin_seed() -> LocalAuthUser:
    now = _now()
    return LocalAuthUser(
        id=_admin_user_id(),
        username=_admin_username(),
        password_hash=hash_password(_admin_password()),
        role="admin",
        display_name="Administrator",
        is_active=True,
        last_login_at=None,
        created_at=now,
        updated_at=now,
    )


def _users_from_store(store: dict[str, Any]) -> list[LocalAuthUser]:
    users = store.get("users") or []
    parsed_users = [LocalAuthUser.from_mapping(item) for item in users if isinstance(item, dict)]
    return sorted(parsed_users, key=lambda item: item.created_at, reverse=True)


def _find_user(users: list[LocalAuthUser], *, username: str | None = None, user_id: uuid.UUID | None = None) -> tuple[int, LocalAuthUser] | tuple[None, None]:
    for index, user in enumerate(users):
        if user_id is not None and user.id == user_id:
            return index, user
        if user_id is None and username is not None and user.username == username:
            return index, user
    return None, None


async def list_local_users(*, active_only: bool = False) -> list[LocalAuthUser]:
    with _STORE_LOCK:
        store = _load_store_locked()
        users = _users_from_store(store)
    if active_only:
        users = [user for user in users if user.is_active]
    return users


async def get_local_user_by_username(username: str) -> LocalAuthUser | None:
    with _STORE_LOCK:
        store = _load_store_locked()
        users = _users_from_store(store)
    for user in users:
        if user.username == username:
            return user
    return None


async def get_local_user_by_id(user_id: uuid.UUID) -> LocalAuthUser | None:
    with _STORE_LOCK:
        store = _load_store_locked()
        users = _users_from_store(store)
    for user in users:
        if user.id == user_id:
            return user
    return None


async def upsert_local_user(
    *,
    username: str,
    password_hash: str,
    role_name: str,
    display_name: str | None = None,
    is_active: bool = True,
    user_id: uuid.UUID | None = None,
    created_at: datetime | None = None,
    updated_at: datetime | None = None,
    last_login_at: datetime | None = None,
) -> LocalAuthUser:
    normalized_role = normalize_role_name(role_name)
    now = updated_at or _now()
    with _STORE_LOCK:
        store = _load_store_locked()
        users = _users_from_store(store)
        index, existing_user = _find_user(users, username=username, user_id=user_id)
        resolved_user_id = user_id or (existing_user.id if existing_user is not None else uuid.uuid5(uuid.NAMESPACE_URL, f"dataagent.local.user.{username.lower()}"))
        resolved_created_at = created_at or (existing_user.created_at if existing_user is not None else now)
        resolved_last_login_at = last_login_at if last_login_at is not None else (existing_user.last_login_at if existing_user is not None else None)
        record = LocalAuthUser(
            id=resolved_user_id,
            username=username,
            password_hash=password_hash,
            role=normalized_role,
            display_name=display_name if display_name is not None else (existing_user.display_name if existing_user is not None else None),
            is_active=is_active if existing_user is None else is_active,
            last_login_at=resolved_last_login_at,
            created_at=resolved_created_at,
            updated_at=now,
        )

        if index is not None:
            users[index] = record
        else:
            users.append(record)

        store["users"] = [item.to_mapping() for item in users]
        _write_store_locked(store)
        return record


async def update_local_user_last_login(user_id: uuid.UUID) -> LocalAuthUser | None:
    with _STORE_LOCK:
        store = _load_store_locked()
        users = _users_from_store(store)
        index, existing_user = _find_user(users, user_id=user_id)
        if index is None or existing_user is None:
            return None

        record = LocalAuthUser(
            id=existing_user.id,
            username=existing_user.username,
            password_hash=existing_user.password_hash,
            role=existing_user.role,
            display_name=existing_user.display_name,
            is_active=existing_user.is_active,
            last_login_at=_now(),
            created_at=existing_user.created_at,
            updated_at=_now(),
        )
        users[index] = record
        store["users"] = [item.to_mapping() for item in users]
        _write_store_locked(store)
        return record


async def update_local_user_role(user_id: uuid.UUID, role_name: str) -> LocalAuthUser | None:
    with _STORE_LOCK:
        store = _load_store_locked()
        users = _users_from_store(store)
        index, existing_user = _find_user(users, user_id=user_id)
        if index is None or existing_user is None:
            return None

        record = LocalAuthUser(
            id=existing_user.id,
            username=existing_user.username,
            password_hash=existing_user.password_hash,
            role=normalize_role_name(role_name),
            display_name=existing_user.display_name,
            is_active=existing_user.is_active,
            last_login_at=existing_user.last_login_at,
            created_at=existing_user.created_at,
            updated_at=_now(),
        )
        users[index] = record
        store["users"] = [item.to_mapping() for item in users]
        _write_store_locked(store)
        return record


async def update_local_user_password(user_id: uuid.UUID, password_hash: str) -> LocalAuthUser | None:
    with _STORE_LOCK:
        store = _load_store_locked()
        users = _users_from_store(store)
        index, existing_user = _find_user(users, user_id=user_id)
        if index is None or existing_user is None:
            return None

        record = LocalAuthUser(
            id=existing_user.id,
            username=existing_user.username,
            password_hash=password_hash,
            role=existing_user.role,
            display_name=existing_user.display_name,
            is_active=existing_user.is_active,
            last_login_at=existing_user.last_login_at,
            created_at=existing_user.created_at,
            updated_at=_now(),
        )
        users[index] = record
        store["users"] = [item.to_mapping() for item in users]
        _write_store_locked(store)
        return record


async def ensure_default_local_admin() -> LocalAuthUser:
    existing_user = await get_local_user_by_username(_admin_username())
    if existing_user is not None:
        return existing_user
    return await upsert_local_user(
        username=_admin_username(),
        password_hash=hash_password(_admin_password()),
        role_name="admin",
        display_name="Administrator",
        is_active=True,
        user_id=_admin_user_id(),
    )
