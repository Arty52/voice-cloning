"""Durable ownership journal; independent of the disposable clone cache."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, ValidationError


class RegistryError(RuntimeError):
    pass


class CloudVoice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sample_hash: str
    voice_id: str | None = None
    created_at: str = ""
    last_used_at: str = ""
    managed: bool = False
    marker: str | None = None
    requires_verification: bool = False
    usage: dict[str, list[str]] = Field(default_factory=dict)

    def record_use(self, run_id: str, now: datetime) -> None:
        cutoff = (now.date() - timedelta(days=29)).isoformat()
        self.usage = {day: runs for day, runs in self.usage.items() if cutoff <= day <= now.date().isoformat()}
        token = sha256(run_id.encode()).hexdigest()
        if not any(token in runs for runs in self.usage.values()):
            self.usage.setdefault(now.date().isoformat(), []).append(token)
        self.last_used_at = now.isoformat()

    def frequency(self, now: datetime) -> int:
        cutoff = (now.date() - timedelta(days=29)).isoformat()
        return sum(len(runs) for day, runs in self.usage.items() if cutoff <= day <= now.date().isoformat())


class PendingMutation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["create", "delete", "promotion"]
    sample_hash: str = ""
    voice_id: str | None = None
    marker: str = ""


class AccountVoices(BaseModel):
    model_config = ConfigDict(extra="forbid")
    voices: dict[str, CloudVoice] = Field(default_factory=dict)
    pending: PendingMutation | None = None
    promotions: dict[str, str] = Field(default_factory=dict)
    operation_floor: int = 0
    operation_reset: int | None = None


class RegistryState(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Literal[1] = 1
    installation_id: str = Field(default_factory=lambda: uuid4().hex)
    accounts: dict[str, AccountVoices] = Field(default_factory=dict)
    candidates: dict[str, dict[str, dict]] = Field(default_factory=dict)


class CloudVoiceStore:
    def __init__(self, path: Path):
        self.path = path
        self.state = RegistryState()
        self._lock = None

    def claim(self) -> None:
        if self._lock is not None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        lock = self.path.with_suffix(".lock").open("a+")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if self.path.exists():
                self.state = RegistryState.model_validate_json(self.path.read_text())
            self._lock = lock
            self.save()
        except (OSError, ValidationError, ValueError, RegistryError) as exc:
            lock.close()
            self._lock = None
            raise RegistryError("Cloud voice state is unavailable or another coordinator is running. Rotation is paused.") from exc

    def account(self, account_id: str) -> AccountVoices:
        self.claim()
        return self.state.accounts.setdefault(account_id, AccountVoices())

    def save(self) -> None:
        if self._lock is None:
            raise RegistryError("Cloud voice registry must be claimed before writing.")
        temporary = None
        try:
            with NamedTemporaryFile(mode="w", dir=self.path.parent, prefix=self.path.name, suffix=".tmp", delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(self.state.model_dump_json(indent=2))
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path)
            directory = os.open(self.path.parent, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        except OSError as exc:
            raise RegistryError("Unable to persist cloud voice state. Rotation is paused.") from exc
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def import_cache(self, cache_path: Path) -> None:
        self.claim()
        if not cache_path.exists():
            return
        try:
            payload = json.loads(cache_path.read_text())
            namespaces = {"default": payload.get("voices", {}), **payload.get("providers", {})}
            for namespace, entries in namespaces.items():
                for fingerprint, entry in entries.items():
                    if isinstance(entry, dict) and isinstance(entry.get("voice_id"), str):
                        self.state.candidates.setdefault(namespace, {}).setdefault(fingerprint, entry)
        except (ValueError, TypeError, AttributeError):
            return  # An untrusted legacy cache is never evidence of ownership by itself.
        self.save()

    def close(self) -> None:
        if self._lock is not None:
            self._lock.close()
            self._lock = None

