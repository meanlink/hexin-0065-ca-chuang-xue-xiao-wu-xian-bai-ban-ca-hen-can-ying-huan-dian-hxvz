from hashlib import sha256
import json

from psycopg.types.json import Jsonb

from core.errors import DomainError
from domain.forest import classify
from domain.scans import scan


def finding(conn, ref):
    row = conn.execute("SELECT * FROM ghost_findings WHERE scan_ref=%s", (ref,)).fetchone()
    if row is None:
        raise DomainError(404, "Scan has no completed texture finding")
    return row


def diagnose(conn, ref):
    item = scan(conn, ref, lock=True)
    if conn.execute("SELECT 1 FROM ghost_findings WHERE scan_ref=%s", (ref,)).fetchone():
        return finding(conn, ref)
    library = conn.execute("SELECT * FROM texture_examples ORDER BY ref LIMIT 200").fetchall()
    label, confidence, metrics = classify(library, item["grid"])
    digest = sha256(json.dumps([item, library], sort_keys=True, default=str).encode()).hexdigest()
    return conn.execute(
        """INSERT INTO ghost_findings (scan_ref,pattern,posterior,patches,library_count,fingerprint)
           VALUES (%s,%s,%s,%s,%s,%s) RETURNING *""",
        (ref, label, confidence, Jsonb(metrics), len(library), digest),
    ).fetchone()
