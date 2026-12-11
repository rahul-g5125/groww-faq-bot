"""Read-only published evidence bundled with a serverless deployment."""
import json
import os
import sqlite3
import tempfile
from functools import lru_cache
from pathlib import Path


def enabled():
    return os.getenv("EVIDENCE_MODE") == "bundle"


@lru_cache(maxsize=1)
def evidence():
    path = Path(__file__).resolve().parents[2] / "data/serverless-evidence.json"
    data = json.loads(path.read_text())
    if data["version"] != 1:
        raise ValueError("Unsupported evidence bundle")
    return data


@lru_cache(maxsize=1)
def database():
    # Per-instance writable SQLite, never a shared persistent database.
    directory = Path(tempfile.mkdtemp(prefix="mf-facts-"))
    path = directory / "catalogue.db"
    with sqlite3.connect(path) as db:
        db.executescript(evidence()["database_sql"])
    return path


def record(key):
    row = evidence()["groww"].get(key)
    if row is None:
        return None
    return {"ids": [key], "documents": [row["document"]],
            "metadatas": [row["metadata"]]}
