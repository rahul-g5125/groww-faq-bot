import sqlite3
from contextlib import closing
from pathlib import Path


def connect(path):
    conn = sqlite3.connect(path, timeout=10)
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def initialize(path, catalogue):
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(connect(path)) as db, db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript(Path(__file__).with_name("schema.sql").read_text())
        for scheme in catalogue["schemes"]:
            sid = scheme["id"]
            db.execute("INSERT OR IGNORE INTO scheme VALUES(?,?,?)", (sid, scheme["name"], scheme["category"]))
            for v in scheme["variants"]:
                db.execute("INSERT OR IGNORE INTO variant VALUES(?,?,?,?,?,?,?)",
                           (v["amfi_code"], sid, v["plan"], v["option"], catalogue["observed_on"],
                            v["isin_growth_or_payout"], v["isin_reinvestment"]))
            for field, record in scheme["current_fields"].items():
                db.execute("""INSERT OR IGNORE INTO field_verification(scheme_id,field,status,reason)
                              VALUES(?,?,?,?)""", (sid, field, record["status"], record["reason"]))


def count(path, outcome):
    with closing(connect(path)) as db, db:
        db.execute("""INSERT INTO service_count VALUES(?,1)
                      ON CONFLICT(outcome) DO UPDATE SET total=total+1""", (outcome,))
