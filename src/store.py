"""ip_output_versions write path (SQLite stand-in for PostgreSQL 16).

Production table (per the problem statement): ip_output_versions with
output_type='chapters', source='ai', prompt_version recorded. This sample
uses SQLite so the write path can be tested without a database server;
only the connection changes in production.
"""
from __future__ import annotations

import json
import sqlite3

SCHEMA = """CREATE TABLE IF NOT EXISTS ip_output_versions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  output_type TEXT NOT NULL,
  source TEXT NOT NULL,
  prompt_version TEXT NOT NULL,
  payload TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
)"""


def open_store(path):
    conn = sqlite3.connect(str(path))
    conn.execute(SCHEMA)
    conn.commit()
    return conn


def write_chapters(conn, chapters, timeline_text, prompt_version):
    payload = json.dumps(
        {"chapters": chapters, "timeline": timeline_text}, ensure_ascii=False
    )
    cur = conn.execute(
        "INSERT INTO ip_output_versions"
        " (output_type, source, prompt_version, payload)"
        " VALUES ('chapters', 'ai', ?, ?)",
        (prompt_version, payload),
    )
    conn.commit()
    return cur.lastrowid


def count_chapters(conn):
    return conn.execute(
        "SELECT COUNT(*) FROM ip_output_versions WHERE output_type = 'chapters'"
    ).fetchone()[0]


def read_chapters(conn):
    rows = conn.execute(
        "SELECT output_type, source, prompt_version, payload"
        " FROM ip_output_versions ORDER BY id"
    ).fetchall()
    return [
        {
            "output_type": r[0],
            "source": r[1],
            "prompt_version": r[2],
            "payload": json.loads(r[3]),
        }
        for r in rows
    ]
