"""Runtime context handed to every agent and stage."""
from __future__ import annotations

import json
import logging
import re
import sys
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

from sqlalchemy import func, select

from .config import Settings, get_settings
from .db import CostEntry, Database, Provenance
from .storage import Workspace, sha256_file

_SECRET_RE = re.compile(r"(?i)(access_token|api[_-]?key|authorization|client_secret|refresh_token)([\"'=:\s]+)([^\s\"'&,}]+)")


class RedactingFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        for key in ("production", "stage", "scene"):
            if hasattr(record, key):
                payload[key] = getattr(record, key)
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return _SECRET_RE.sub(r"\1\2[REDACTED]", json.dumps(payload))


def setup_logging(level: str = "INFO", logfile: Path | None = None) -> None:
    root = logging.getLogger("studio")
    if root.handlers:
        return
    root.setLevel(level)
    h = logging.StreamHandler(sys.stderr)
    h.setFormatter(RedactingFormatter())
    root.addHandler(h)
    if logfile:
        logfile.parent.mkdir(parents=True, exist_ok=True)
        fh = logging.FileHandler(logfile)
        fh.setFormatter(RedactingFormatter())
        root.addHandler(fh)


class BudgetExceeded(RuntimeError):
    pass


@dataclass
class StudioContext:
    settings: Settings
    db: Database
    workspace: Workspace
    preset_override: str | None = None  # e.g. "test" for small fast renders
    log: logging.Logger = field(default_factory=lambda: logging.getLogger("studio"))

    @classmethod
    def create(cls, production_id: str, settings: Settings | None = None, db: Database | None = None,
               preset_override: str | None = None) -> "StudioContext":
        settings = settings or get_settings()
        db = db or Database(settings)
        ws = Workspace(settings.productions_dir, production_id)
        setup_logging(logfile=settings.data_dir / "logs" / "studio.log")
        return cls(settings=settings, db=db, workspace=ws, preset_override=preset_override)

    @property
    def production_id(self) -> str:
        return self.workspace.id

    @cached_property
    def llm(self):
        from .llm import make_llm
        return make_llm(self)

    def preset_for(self, cut: str):
        base = "vertical" if cut == "short" else "horizontal"
        name = f"{self.preset_override}_{base}" if self.preset_override else base
        return self.settings.preset(name)

    # ------------------------------------------------------------ costs
    def spent_usd(self) -> float:
        with self.db.session() as s:
            v = s.scalar(select(func.coalesce(func.sum(CostEntry.usd), 0.0)).where(CostEntry.production_id == self.production_id))
            return float(v or 0.0)

    def budget_usd(self) -> float:
        m = self.workspace.manifest()
        long = "longform" in m.get("formats", [])
        b = self.settings.budget
        return b.max_usd_per_short + (b.max_usd_per_long if long else 0)

    def charge(self, stage: str, provider: str, item: str, usd: float, quantity: float = 0, unit: str = "") -> None:
        with self.db.session() as s:
            s.add(CostEntry(production_id=self.production_id, stage=stage, provider=provider, item=item,
                            quantity=quantity, unit=unit, usd=usd))

    def ensure_budget(self, projected_usd: float) -> None:
        if self.spent_usd() + projected_usd > self.budget_usd():
            raise BudgetExceeded(f"budget {self.budget_usd():.2f} USD would be exceeded")

    # ------------------------------------------------------------ provenance
    def record_asset(self, path: str | Path, kind: str, generator: str, licence: str, model: str = "",
                     prompt_hash: str = "", publishable: bool = True, cost_usd: float = 0.0) -> str:
        p = Path(path)
        digest = sha256_file(p)
        with self.db.session() as s:
            s.add(Provenance(production_id=self.production_id, path=str(p), sha256=digest, kind=kind,
                             generator=generator, model=model, licence=licence, prompt_hash=prompt_hash,
                             publishable=publishable, cost_usd=cost_usd))
        return digest

    def provenance(self) -> list[Provenance]:
        with self.db.session() as s:
            return list(s.scalars(select(Provenance).where(Provenance.production_id == self.production_id)))
