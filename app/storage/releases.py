"""Pin one immutable release directory for the duration of a request."""
from contextlib import closing
from pathlib import Path
from app.storage.db import connect


def location(database, release):
    return database.parent / (database.name + ".releases") / release


def pointer(database):
    with closing(connect(database)) as db:
        return db.execute("SELECT current_id,previous_id FROM published_snapshot WHERE singleton=1").fetchone()


def publish(database, release):
    with closing(connect(database)) as db, db:
        db.execute("""INSERT INTO published_snapshot VALUES(1,?, 'base')
            ON CONFLICT(singleton) DO UPDATE SET previous_id=current_id,current_id=excluded.current_id
            WHERE current_id<>excluded.current_id""",(release,))


def pin(database):
    row = pointer(database)
    return location(database,row[0]) if row and row[0] != "base" else None
