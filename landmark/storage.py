"""SQLite persistence and compare-and-set publication of verified source."""

from contextlib import closing
import json
from pathlib import Path
import sqlite3


class RunStore:
    def __init__(self, directory):
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = directory / "runs.sqlite3"
        with closing(self.connect()) as connection, connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS runs (
                    id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    proposal TEXT,
                    approved_source TEXT
                )
            """)

    def connect(self):
        return sqlite3.connect(self.path, timeout=5)

    def insert(self, run, proposal):
        with closing(self.connect()) as connection, connection:
            connection.execute(
                "INSERT INTO runs (id, status, payload, proposal) VALUES (?, ?, ?, ?)",
                (run["id"], run["status"], json.dumps(run), json.dumps(proposal)),
            )

    def list_runs(self):
        with closing(self.connect()) as connection:
            rows = connection.execute("SELECT payload FROM runs ORDER BY rowid DESC").fetchall()
        return [json.loads(row[0]) for row in rows]

    def get(self, run_id):
        with closing(self.connect()) as connection:
            row = connection.execute(
                "SELECT payload, proposal FROM runs WHERE id = ?", (run_id,)
            ).fetchone()
        if row is None:
            return None
        return json.loads(row[0]), json.loads(row[1])

    def publish(self, run, approved_source):
        with closing(self.connect()) as connection, connection:
            updated = connection.execute(
                """UPDATE runs SET status = ?, payload = ?, approved_source = ?
                   WHERE id = ? AND status = 'proposed'""",
                (run["status"], json.dumps(run), approved_source, run["id"]),
            )
        return updated.rowcount == 1

    def source(self, run_id):
        with closing(self.connect()) as connection:
            row = connection.execute(
                "SELECT approved_source FROM runs WHERE id = ? AND status = 'verified'", (run_id,)
            ).fetchone()
        return row[0] if row is not None else None
