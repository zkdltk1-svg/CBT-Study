import hashlib
import json
import sqlite3
from pathlib import Path


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class Store:
    """One writer per job. Transactions survive interruption; failed work is never cached."""
    def __init__(self, folder):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.folder / 'cache.sqlite', timeout=30)
        self.db.execute('pragma journal_mode=WAL')
        self.db.execute('create table if not exists cache (key text primary key, payload text not null)')

    def get(self, key):
        row = self.db.execute('select payload from cache where key=?', (key,)).fetchone()
        return json.loads(row[0]) if row else None

    def put(self, key, value):
        with self.db:
            self.db.execute('insert or replace into cache values (?,?)', (key, json.dumps(value, ensure_ascii=False)))

    def close(self):
        self.db.close()
