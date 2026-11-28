"""Production workspace: directory layout, JSON artefacts and the resumable manifest."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import shutil
import tarfile
import tempfile
from pathlib import Path
from typing import Any, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


def sha256_file(path: str | Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(chunk):
            h.update(block)
    return h.hexdigest()


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.replace(tmp, path)


class Workspace:
    """data/productions/<id>/ — the single source of truth for a production."""

    SUBDIRS = ("characters", "scenes", "audio", "clips", "renders", "exports", "logs")

    def __init__(self, root: Path, production_id: str):
        self.id = production_id
        self.dir = root / production_id
        for sub in self.SUBDIRS:
            (self.dir / sub).mkdir(parents=True, exist_ok=True)
        self.manifest_path = self.dir / "manifest.json"
        if not self.manifest_path.exists():
            self._write_manifest({"production_id": production_id, "created_at": _now(), "stages": {}, "notes": []})

    # ---------------------------------------------------------------- manifest
    def manifest(self) -> dict[str, Any]:
        return json.loads(self.manifest_path.read_text())

    def _write_manifest(self, m: dict[str, Any]) -> None:
        atomic_write_text(self.manifest_path, json.dumps(m, indent=2, sort_keys=True))

    def stage_state(self, stage: str) -> dict[str, Any]:
        return self.manifest()["stages"].get(stage, {})

    def set_stage_state(self, stage: str, **fields: Any) -> None:
        m = self.manifest()
        st = m["stages"].setdefault(stage, {})
        st.update(fields)
        st["updated_at"] = _now()
        self._write_manifest(m)

    def invalidate(self, stages: list[str], scene_id: str | None = None) -> None:
        """Mark stages dirty. With scene_id, only that scene is marked for regeneration."""
        m = self.manifest()
        for stage in stages:
            st = m["stages"].setdefault(stage, {})
            if scene_id:
                dirty = set(st.get("dirty_scenes", []))
                dirty.add(scene_id)
                st["dirty_scenes"] = sorted(dirty)
            st["status"] = "dirty"
        self._write_manifest(m)

    def note(self, text: str) -> None:
        m = self.manifest()
        m.setdefault("notes", []).append({"ts": _now(), "text": text})
        self._write_manifest(m)

    # ---------------------------------------------------------------- artefacts
    def path(self, *parts: str) -> Path:
        return self.dir.joinpath(*parts)

    def rel(self, p: str | Path) -> str:
        return str(Path(p).resolve().relative_to(self.dir.resolve()))

    def abs(self, rel: str) -> Path:
        p = Path(rel)
        return p if p.is_absolute() else self.dir / p

    def save(self, name: str, model: BaseModel) -> Path:
        p = self.dir / name
        atomic_write_text(p, model.model_dump_json(indent=2))
        return p

    def load(self, name: str, cls: type[T]) -> T:
        return cls.model_validate_json((self.dir / name).read_text())

    def exists(self, name: str) -> bool:
        return (self.dir / name).exists()

    def try_load(self, name: str, cls: type[T]) -> T | None:
        try:
            return self.load(name, cls)
        except (FileNotFoundError, ValueError):
            return None


def backup(data_dir: Path, out_dir: Path, include_media: bool = False) -> Path:
    """Tarball of the DB, settings override and manifests/JSON (optionally media)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    target = out_dir / f"studio-backup-{stamp}.tar.gz"
    media_ext = {".mp4", ".wav", ".png", ".jpg", ".ass", ".srt"}
    with tarfile.open(target, "w:gz") as tar:
        db_file = data_dir / "studio.db"
        if db_file.exists():  # consistent snapshot even while the DB is in use (WAL mode)
            import sqlite3
            snap = out_dir / f".snapshot-{stamp}.db"
            src, dst = sqlite3.connect(db_file), sqlite3.connect(snap)
            with dst:
                src.backup(dst)
            src.close()
            dst.close()
            tar.add(snap, arcname="studio.db")
            snap.unlink()
        for p in sorted(data_dir.rglob("*")):
            if not p.is_file() or "models" in p.relative_to(data_dir).parts or "backups" in p.parts:
                continue
            if p.name.startswith("studio.db") or p.name.startswith("queue.db"):
                continue  # DB added above as a consistent snapshot; queue state is transient
            if p.suffix in media_ext and not include_media:
                continue
            tar.add(p, arcname=str(p.relative_to(data_dir)))
    return target


def restore(archive: Path, data_dir: Path) -> None:
    with tarfile.open(archive, "r:gz") as tar:
        tar.extractall(data_dir, filter="data")


def copy_into(src: Path, dst: Path) -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    return dst


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
