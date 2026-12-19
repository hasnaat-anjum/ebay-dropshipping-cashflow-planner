"""Named-plan storage: one atomic JSON file with a ``.bak`` safety copy.

Writes go to a temp file in the same directory and are ``os.replace``-d
into place, so a crash mid-write can never leave a half-written store.
Before each replace the previous good file is copied to ``<file>.bak``;
if the main file is ever corrupt, loading falls back to that backup.
Every save/delete is also appended to a small history log in the file.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from .models import Plan, PlanError

DEFAULT_STORE = Path.home() / ".ebay-cashflow-planner" / "plans.json"


class StoreError(ValueError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class PlanStore:
    def __init__(self, path=None):
        self.path = Path(path) if path else DEFAULT_STORE

    # -- raw load/save ----------------------------------------------------
    def _load_raw(self) -> dict:
        for candidate in (self.path, self.path.with_suffix(
                self.path.suffix + ".bak")):
            if candidate.exists():
                try:
                    data = json.loads(candidate.read_text(encoding="utf-8"))
                    if isinstance(data, dict) and isinstance(
                            data.get("plans"), dict):
                        data.setdefault("history", [])
                        return data
                except (json.JSONDecodeError, OSError):
                    continue
        if self.path.exists():
            raise StoreError(
                f"plan store {self.path} is corrupt and no usable backup "
                f"exists; move it aside and try again")
        return {"version": 1, "plans": {}, "history": []}

    def _save_raw(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists():
            shutil.copyfile(self.path,
                            self.path.with_suffix(self.path.suffix + ".bak"))
        fd, tmp = tempfile.mkstemp(dir=str(self.path.parent),
                                   prefix=".plans-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(data, fh, indent=2, sort_keys=True)
                fh.write("\n")
            os.replace(tmp, self.path)
        except BaseException:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise

    # -- public API ---------------------------------------------------------
    def save(self, name: str, plan: Plan) -> dict:
        name = str(name).strip()
        if not name:
            raise StoreError("plan name must not be empty")
        plan.validate()
        data = self._load_raw()
        entry = {"plan": plan.to_dict(), "saved_at": _now()}
        data["plans"][name] = entry
        data["history"].append({"action": "save", "name": name, "at": _now()})
        data["history"] = data["history"][-200:]
        self._save_raw(data)
        return entry

    def get(self, name: str) -> Plan:
        data = self._load_raw()
        if name not in data["plans"]:
            raise StoreError(
                f"no saved plan named {name!r}; saved plans: "
                + (", ".join(sorted(data["plans"])) or "(none)"))
        try:
            return Plan.from_dict(data["plans"][name]["plan"])
        except PlanError as exc:
            raise StoreError(f"saved plan {name!r} is invalid: {exc}") from exc

    def list(self) -> list:
        data = self._load_raw()
        return [{"name": name, "saved_at": entry.get("saved_at", "")}
                for name, entry in sorted(data["plans"].items())]

    def delete(self, name: str) -> None:
        data = self._load_raw()
        if name not in data["plans"]:
            raise StoreError(f"no saved plan named {name!r}")
        del data["plans"][name]
        data["history"].append({"action": "delete", "name": name, "at": _now()})
        self._save_raw(data)

    def history(self) -> list:
        return list(self._load_raw().get("history", []))
