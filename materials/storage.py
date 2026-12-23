import sqlite3
from contextlib import closing, contextmanager

from .validation import Error, TEMPLATE, parse_csv

SCHEMA = (
    """CREATE TABLE materials (
        material_code TEXT PRIMARY KEY NOT NULL,
        name TEXT NOT NULL, remark TEXT NOT NULL DEFAULT ''
    )""",
    """CREATE TABLE locations (
        location_code TEXT PRIMARY KEY NOT NULL,
        map_name TEXT NOT NULL,
        material_code TEXT REFERENCES materials(material_code),
        quantity INTEGER NOT NULL DEFAULT 0 CHECK(typeof(quantity)='integer' AND quantity>=0),
        x REAL, y REAL, yaw REAL, height REAL CHECK(height>=0),
        CHECK(material_code IS NOT NULL OR quantity=0),
        CHECK((x IS NULL AND y IS NULL AND yaw IS NULL) OR
              (x IS NOT NULL AND y IS NOT NULL AND yaw IS NOT NULL))
    )""",
    "CREATE INDEX locations_material ON locations(material_code)",
    "CREATE INDEX locations_map ON locations(map_name)",
)


@contextmanager
def database(path, write=False):
    with closing(sqlite3.connect(path, timeout=10)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        with db:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db


def replace(db, items, bins):
    db.execute("DELETE FROM locations")
    db.execute("DELETE FROM materials")
    db.executemany("INSERT INTO materials VALUES (:material_code,:name,:remark)", items)
    db.executemany("""INSERT INTO locations VALUES
        (:location_code,:map_name,:material_code,:quantity,:x,:y,:yaw,:height)""", bins)


def initialize(path):
    with database(path, True) as db:
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if tables == {"materials", "locations"}:
            return
        if tables:
            raise Error("数据库结构不兼容，请检查数据目录")
        items, bins, _ = parse_csv(TEMPLATE.read_text(encoding="utf-8"))
        for statement in SCHEMA:
            db.execute(statement)
        replace(db, items, bins)
