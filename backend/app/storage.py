import hashlib
import hmac
import json
import secrets
import shutil
import sqlite3
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl

from .config import Settings
from .fidelity import PhotoCamera
from .schemas import Annotation, Job, MeshInfo, Model

CAPTURE_TTL = 600  # seconds a phone-capture QR stays usable
CAPTURE_GRACE = 600  # keep used rows a little longer so the desktop can still read the job ID


def utc(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, UTC).isoformat()


class Storage:
    def __init__(self, config: Settings) -> None:
        self.config = config
        root = config.data.resolve()
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.work = root / "work"
        self.models = root / "models"
        self.models.mkdir(exist_ok=True, mode=0o700)
        self.lock = (root / ".lock").open("a+b")
        try:
            if sys.platform == "win32":
                self.lock.seek(0)
                msvcrt.locking(self.lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.lock.close()
            raise RuntimeError("Another backend process owns this data directory") from None
        database_path = root / "vision3d.sqlite3"
        database_path.touch(mode=0o600, exist_ok=True)
        database_path.chmod(0o600)
        self.db = sqlite3.connect(database_path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            PRAGMA foreign_keys=ON;
            CREATE TABLE IF NOT EXISTS models (
                id TEXT PRIMARY KEY, owner TEXT NOT NULL, name TEXT NOT NULL, provider TEXT NOT NULL,
                info TEXT NOT NULL, created REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY, owner TEXT NOT NULL, status TEXT NOT NULL, stage TEXT NOT NULL,
                error TEXT, provider TEXT, model_id TEXT REFERENCES models(id) ON DELETE SET NULL,
                created REAL NOT NULL, updated REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS shares (
                hash TEXT PRIMARY KEY, model_id TEXT NOT NULL REFERENCES models(id) ON DELETE CASCADE,
                expires REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS placements (
                model_id TEXT PRIMARY KEY REFERENCES models(id) ON DELETE CASCADE, data TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS texture_drafts (
                job_id TEXT PRIMARY KEY REFERENCES jobs(id) ON DELETE CASCADE,
                name TEXT NOT NULL, info TEXT NOT NULL, placement TEXT
            );
            CREATE TABLE IF NOT EXISTS captures (
                hash TEXT PRIMARY KEY, owner TEXT NOT NULL, expires REAL NOT NULL, job_id TEXT
            );
            CREATE TABLE IF NOT EXISTS model_meta (
                model_id TEXT PRIMARY KEY REFERENCES models(id) ON DELETE CASCADE,
                tags TEXT NOT NULL DEFAULT '[]',
                annotations TEXT NOT NULL DEFAULT '[]'
            );
            CREATE INDEX IF NOT EXISTS jobs_owner_created ON jobs(owner, created);
            CREATE INDEX IF NOT EXISTS models_owner_created ON models(owner, created);
        """)
        secret_path = root / "session.key"
        if not secret_path.exists():
            # The entire data directory is private.
            secret_path.write_bytes(secrets.token_bytes(32))
            secret_path.chmod(0o600)
        self.secret = secret_path.read_bytes()
        self.recover()

    def recover(self) -> None:
        now = time.time()
        error = json.dumps(
            {"code": "INTERRUPTED", "message": "The backend restarted before this job finished."}
        )
        with self.db:
            self.db.execute(
                "UPDATE jobs SET status='failed', stage='failed', error=?, updated=? "
                "WHERE status IN ('queued','processing')",
                (error, now),
            )
        self.prune(now)
        if self.work.exists():
            shutil.rmtree(self.work)
        self.work.mkdir(mode=0o700)
        known = {row[0] for row in self.db.execute("SELECT id FROM models UNION SELECT job_id FROM texture_drafts")}
        for file in self.models.iterdir():
            if file.name.split(".")[0] not in known:
                file.unlink()

    def prune(self, now: float | None = None) -> None:
        now = time.time() if now is None else now
        cutoff = now - self.config.retention_days * 86400
        with self.db:
            drafts = self.db.execute(
                "DELETE FROM texture_drafts WHERE job_id IN (SELECT id FROM jobs WHERE updated < ? OR created < ?) "
                "RETURNING job_id", (now - 86400, cutoff),
            ).fetchall()
            self.db.execute(
                "DELETE FROM jobs WHERE created < ? AND status NOT IN ('queued','processing')", (cutoff,)
            )
            models = self.db.execute(
                "DELETE FROM models WHERE created < ? RETURNING id", (cutoff,)
            ).fetchall()
            self.db.execute("DELETE FROM shares WHERE expires <= ?", (now,))
            self.db.execute("DELETE FROM captures WHERE expires <= ?", (now - CAPTURE_GRACE,))
        for row in models:
            self.remove_files(row["id"])
        for row in drafts:
            self.remove_files(row["job_id"])

    def close(self) -> None:
        self.db.close()
        self.lock.close()

    def owner(self, cookie: str | None) -> tuple[str, str | None]:
        if cookie and len(cookie) < 150:
            key, separator, signature = cookie.partition(".")
            if (
                separator
                and key.isascii()
                and signature.isascii()
                and hmac.compare_digest(signature, self.sign(key))
            ):
                return key, None
        key = secrets.token_urlsafe(24)
        return key, f"{key}.{self.sign(key)}"

    def sign(self, key: str) -> str:
        return hmac.new(self.secret, key.encode(), hashlib.sha256).hexdigest()

    def new_job(self, key: str, owner: str) -> None:
        now = time.time()
        with self.db:
            self.db.execute(
                "INSERT INTO jobs(id,owner,status,stage,created,updated) VALUES(?,?,'queued','queued',?,?)",
                (key, owner, now, now),
            )

    def transition(
        self,
        key: str,
        status: str,
        stage: str,
        *,
        error: dict[str, str] | None = None,
        provider: str | None = None,
    ) -> bool:
        with self.db:
            result = self.db.execute(
                "UPDATE jobs SET status=?,stage=?,error=?,provider=COALESCE(?,provider),updated=? "
                "WHERE id=? AND status IN ('queued','processing')",
                (status, stage, json.dumps(error) if error else None, provider, time.time(), key),
            )
        return result.rowcount == 1

    def job(self, key: str, owner: str) -> Job | None:
        row = self.db.execute("SELECT * FROM jobs WHERE id=? AND owner=?", (key, owner)).fetchone()
        return self.read_job(row) if row else None

    def jobs(self, owner: str, limit: int, offset: int) -> list[Job]:
        return [
            self.read_job(row)
            for row in self.db.execute(
                "SELECT * FROM jobs WHERE owner=? ORDER BY created DESC LIMIT ? OFFSET ?",
                (owner, limit, offset),
            )
        ]

    @staticmethod
    def read_job(row: sqlite3.Row) -> Job:
        return Job(
            job_id=row["id"],
            status=row["status"],
            stage=row["stage"],
            provider=row["provider"],
            error=json.loads(row["error"]) if row["error"] else None,
            model_id=row["model_id"],
            created_at=utc(row["created"]),
            updated_at=utc(row["updated"]),
        )

    def path(self, key: str) -> Path:
        return self.models / f"{key}.glb"

    def placed_path(self, key: str) -> Path:
        return self.models / f"{key}.placed.glb"

    def photo_path(self, key: str) -> Path:
        return self.models / f"{key}.photo.png"

    def served_path(self, key: str) -> Path:
        """The GLB every viewer receives: the saved placement if there is one, else the original."""
        placed = self.placed_path(key)
        return placed if placed.is_file() else self.path(key)

    def remove_files(self, key: str) -> None:
        for path in (self.path(key), self.placed_path(key), self.photo_path(key)):
            path.unlink(missing_ok=True)

    def publish(
        self, job: str, owner: str, provider: str, info: MeshInfo, file: Path, photo: Path | None = None
    ) -> None:
        model = secrets.token_hex(16)
        dest = self.path(model)
        file.replace(dest)
        if photo is not None and photo.is_file():
            photo.replace(self.photo_path(model))
        try:
            with self.db:
                now = time.time()
                self.db.execute(
                    "INSERT INTO models VALUES(?,?,?,?,?,?)",
                    (model, owner, f"Model {model[:8]}", provider, info.model_dump_json(), now),
                )
                result = self.db.execute(
                    "UPDATE jobs SET status='succeeded',stage='complete',model_id=?,updated=? "
                    "WHERE id=? AND status='processing'",
                    (model, now, job),
                )
                if result.rowcount != 1:
                    raise RuntimeError("Job is no longer active")
        except BaseException:
            self.remove_files(model)
            raise

    def original_info(self, key: str) -> MeshInfo:
        row = self.db.execute("SELECT info FROM models WHERE id=?", (key,)).fetchone()
        return MeshInfo.model_validate_json(row["info"])

    def placement_snapshot(self, key: str) -> str | None:
        row = self.db.execute("SELECT data FROM placements WHERE model_id=?", (key,)).fetchone()
        return str(row["data"]) if row else None

    def publish_texture_draft(self, job: str, info: MeshInfo, folder: Path) -> None:
        name = (folder.parent / "name.txt").read_text()
        placed = folder / "model.placed.glb"
        placement = folder.parent / "placement.json"
        placement_data = placement.read_text() if placed.is_file() else None
        try:
            (folder / "model.glb").replace(self.path(job))
            if placed.is_file():
                placed.replace(self.placed_path(job))
            with self.db:
                changed = self.db.execute(
                    "UPDATE jobs SET status='succeeded',stage='complete',updated=? "
                    "WHERE id=? AND status='processing'", (time.time(), job),
                )
                if changed.rowcount != 1:
                    raise RuntimeError("Job is no longer active")
                self.db.execute(
                    "INSERT INTO texture_drafts VALUES(?,?,?,?)",
                    (job, name, info.model_dump_json(), placement_data),
                )
        except BaseException:
            self.remove_files(job)
            raise

    def has_texture_draft(self, job: str, owner: str) -> bool:
        return self.db.execute(
            "SELECT 1 FROM texture_drafts JOIN jobs ON job_id=id WHERE job_id=? AND owner=?", (job, owner)
        ).fetchone() is not None

    def save_texture_draft(self, job: str, owner: str) -> Model | None:
        with self.db:
            draft = self.db.execute(
                "SELECT d.*, j.provider FROM texture_drafts d JOIN jobs j ON d.job_id=j.id "
                "WHERE d.job_id=? AND j.owner=?", (job, owner),
            ).fetchone()
            if draft:
                self.db.execute(
                    "INSERT INTO models VALUES(?,?,?,?,?,?)",
                    (job, owner, draft["name"], draft["provider"], draft["info"], time.time()),
                )
                if draft["placement"]:
                    self.db.execute("INSERT INTO placements VALUES(?,?)", (job, draft["placement"]))
                self.db.execute("UPDATE jobs SET model_id=? WHERE id=?", (job, job))
                self.db.execute("DELETE FROM texture_drafts WHERE job_id=?", (job,))
        return self.model(job, owner)

    def discard_texture_draft(self, job: str, owner: str) -> None:
        with self.db:
            removed = self.db.execute(
                "DELETE FROM texture_drafts WHERE job_id=? AND job_id IN (SELECT id FROM jobs WHERE owner=?)",
                (job, owner),
            )
        if removed.rowcount:
            self.remove_files(job)

    def save_placement(self, key: str, data: dict[str, Any]) -> None:
        with self.db:
            if data["placement"] is None:
                self.db.execute("DELETE FROM placements WHERE model_id=?", (key,))
            else:
                self.db.execute(
                    "INSERT INTO placements VALUES(?,?) ON CONFLICT(model_id) DO UPDATE SET data=excluded.data",
                    (key, json.dumps(data)),
                )

    def read_model(self, row: sqlite3.Row) -> Model:
        info = json.loads(row["info"])
        saved = self.db.execute("SELECT data FROM placements WHERE model_id=?", (row["id"],)).fetchone()
        extra: dict[str, Any] = {}
        if saved:
            placed = json.loads(saved["data"])
            extra = {
                "placement": placed["placement"],
                "measured_dimensions_m": placed["measured_dimensions_m"],
                "measured_axes": placed.get("measured_axes")
                or (
                    [placed["placement"]["measurement"]["axis"]]
                    if placed["placement"].get("measurement")
                    else []
                ),
            }
            if placed["photo_camera"]:
                info["photo_camera"] = PhotoCamera.model_validate(placed["photo_camera"])
        meta = self.db.execute(
            "SELECT tags, annotations FROM model_meta WHERE model_id=?", (row["id"],)
        ).fetchone()
        tags: list[str] = json.loads(meta["tags"]) if meta else []
        annotations: list[Annotation] = (
            [Annotation.model_validate(item) for item in json.loads(meta["annotations"])] if meta else []
        )
        has_photo = self.photo_path(row["id"]).is_file()
        return Model(
            **info,
            **extra,
            photo_url=f"{self.config.base}/v1/models/{row['id']}/photo" if has_photo else None,
            id=row["id"],
            name=row["name"],
            provider=row["provider"],
            created_at=utc(row["created"]),
            glb_url=f"{self.config.base}/v1/models/{row['id']}/glb",
            tags=tags,
            annotations=annotations,
        )

    def update_model(
        self, key: str, owner: str, *, name: str | None = None, tags: list[str] | None = None
    ) -> Model | None:
        row = self.db.execute("SELECT 1 FROM models WHERE id=? AND owner=?", (key, owner)).fetchone()
        if not row:
            return None
        with self.db:
            if name is not None:
                self.db.execute("UPDATE models SET name=? WHERE id=? AND owner=?", (name, key, owner))
            if tags is not None:
                self.db.execute(
                    "INSERT INTO model_meta(model_id, tags) VALUES(?, ?) "
                    "ON CONFLICT(model_id) DO UPDATE SET tags=excluded.tags",
                    (key, json.dumps(tags)),
                )
        return self.model(key, owner)

    def save_annotations(self, key: str, owner: str, annotations: list[Annotation]) -> Model | None:
        row = self.db.execute("SELECT 1 FROM models WHERE id=? AND owner=?", (key, owner)).fetchone()
        if not row:
            return None
        payload = json.dumps([item.model_dump() for item in annotations])
        with self.db:
            self.db.execute(
                "INSERT INTO model_meta(model_id, annotations) VALUES(?, ?) "
                "ON CONFLICT(model_id) DO UPDATE SET annotations=excluded.annotations",
                (key, payload),
            )
        return self.model(key, owner)

    def model(self, key: str, owner: str) -> Model | None:
        row = self.db.execute("SELECT * FROM models WHERE id=? AND owner=?", (key, owner)).fetchone()
        return self.read_model(row) if row else None

    def list_models(self, owner: str, limit: int, offset: int) -> list[Model]:
        return [
            self.read_model(row)
            for row in self.db.execute(
                "SELECT * FROM models WHERE owner=? ORDER BY created DESC LIMIT ? OFFSET ?",
                (owner, limit, offset),
            )
        ]

    def delete(self, key: str, owner: str) -> bool:
        with self.db:
            result = self.db.execute("DELETE FROM models WHERE id=? AND owner=?", (key, owner))
        if result.rowcount == 1:
            self.remove_files(key)
            return True
        return False

    def share(self, model: str) -> tuple[str, float]:
        token = secrets.token_urlsafe(24)
        expires = time.time() + self.config.share_ttl
        with self.db:
            self.db.execute("INSERT INTO shares VALUES(?,?,?)", (digest(token), model, expires))
        return token, expires

    def shared(self, token: str) -> tuple[Model, float] | None:
        """The shared model (with its saved placement) and the link's expiry."""
        row = self.db.execute(
            "SELECT models.*, shares.expires AS share_expires FROM shares JOIN models "
            "ON shares.model_id=models.id WHERE shares.hash=?",
            (digest(token),),
        ).fetchone()
        return (self.read_model(row), float(row["share_expires"])) if row else None

    def list_shares(self, model: str, owner: str) -> list[tuple[str, float]]:
        """Live links for an owned model as (share id, expiry). The id is a prefix of the token's hash, so the
        token itself is never stored or returned."""
        rows = self.db.execute(
            "SELECT shares.hash, shares.expires FROM shares JOIN models ON shares.model_id=models.id "
            "WHERE models.id=? AND models.owner=? AND shares.expires>? ORDER BY shares.expires",
            (model, owner, time.time()),
        ).fetchall()
        return [(row["hash"][:SHARE_ID_LENGTH], float(row["expires"])) for row in rows]

    def revoke_share_id(self, model: str, owner: str, share_id: str) -> bool:
        if len(share_id) != SHARE_ID_LENGTH or not all(c in "0123456789abcdef" for c in share_id):
            return False
        with self.db:
            result = self.db.execute(
                "DELETE FROM shares WHERE substr(hash,1,?)=? AND model_id IN "
                "(SELECT id FROM models WHERE id=? AND owner=?)",
                (SHARE_ID_LENGTH, share_id, model, owner),
            )
        return result.rowcount > 0

    def revoke_share(self, model: str, owner: str, token: str) -> bool:
        with self.db:
            result = self.db.execute(
                "DELETE FROM shares WHERE hash=? AND model_id IN (SELECT id FROM models WHERE id=? AND owner=?)",
                (digest(token), model, owner),
            )
        return result.rowcount == 1

    def new_capture(self, owner: str) -> tuple[str, float]:
        token = secrets.token_urlsafe(24)
        expires = time.time() + CAPTURE_TTL
        with self.db:
            self.db.execute(
                "INSERT INTO captures(hash,owner,expires) VALUES(?,?,?)", (digest(token), owner, expires)
            )
        return token, expires

    def capture(self, token: str) -> dict[str, Any] | None:
        row = self.db.execute(
            "SELECT owner, expires, job_id FROM captures WHERE hash=?", (digest(token),)
        ).fetchone()
        return dict(row) if row else None

    def claim_capture(self, token: str, job_id: str) -> bool:
        """Bind the one phone upload to this capture link. False if expired or already used."""
        with self.db:
            result = self.db.execute(
                "UPDATE captures SET job_id=? WHERE hash=? AND job_id IS NULL AND expires>?",
                (job_id, digest(token), time.time()),
            )
        return result.rowcount == 1


SHARE_ID_LENGTH = 16


def share_id(token: str) -> str:
    return digest(token)[:SHARE_ID_LENGTH]


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
