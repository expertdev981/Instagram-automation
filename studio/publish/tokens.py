"""Encrypted OAuth token vault (Fernet, key from STUDIO_SECRET_KEY). Tokens never touch logs or manifests."""
from __future__ import annotations

import datetime as dt
import json

from cryptography.fernet import Fernet, InvalidToken

from ..config import Settings
from ..db import Database, OAuthToken


class VaultError(RuntimeError):
    pass


class TokenVault:
    def __init__(self, settings: Settings, db: Database):
        key = settings.secrets.studio_secret_key
        if not key:
            raise VaultError("STUDIO_SECRET_KEY is not set; publishing is disabled (see docs/CREDENTIALS.md)")
        try:
            self.f = Fernet(key.encode())
        except (ValueError, TypeError) as e:
            raise VaultError("STUDIO_SECRET_KEY is not a valid Fernet key") from e
        self.db = db

    def save(self, platform: str, data: dict, account_id: str = "", account_name: str = "",
             expires_at: dt.datetime | None = None) -> None:
        blob = self.f.encrypt(json.dumps(data).encode()).decode()
        with self.db.session() as s:
            row = s.get(OAuthToken, platform) or OAuthToken(platform=platform)
            row.blob, row.account_id, row.account_name, row.expires_at = blob, account_id, account_name, expires_at
            s.merge(row)
        self.db.audit("vault", "token_saved", platform, account=account_name or account_id,
                      expires_at=expires_at.isoformat() if expires_at else None)

    def load(self, platform: str) -> dict | None:
        with self.db.session() as s:
            row = s.get(OAuthToken, platform)
            if row is None:
                return None
            try:
                data = json.loads(self.f.decrypt(row.blob.encode()))
            except InvalidToken as e:
                raise VaultError(f"cannot decrypt {platform} token (secret key changed?)") from e
            data["_account_id"], data["_account_name"] = row.account_id, row.account_name
            data["_expires_at"] = row.expires_at.isoformat() if row.expires_at else None
            return data

    def delete(self, platform: str) -> None:
        with self.db.session() as s:
            row = s.get(OAuthToken, platform)
            if row:
                s.delete(row)
        self.db.audit("vault", "token_deleted", platform)

    def status(self) -> dict[str, dict]:
        out = {}
        with self.db.session() as s:
            for row in s.query(OAuthToken).all():
                exp = row.expires_at
                if exp is not None and exp.tzinfo is None:
                    exp = exp.replace(tzinfo=dt.timezone.utc)
                out[row.platform] = {"account": row.account_name or row.account_id,
                                     "expires_at": exp.isoformat() if exp else None,
                                     "expired": bool(exp and exp < dt.datetime.now(dt.timezone.utc))}
        return out
