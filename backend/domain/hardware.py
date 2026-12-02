from core.errors import DomainError


def head(conn, code, lock=False):
    sql = "SELECT * FROM wiper_heads WHERE code=%s"
    row = conn.execute(sql + (" FOR UPDATE" if lock else ""), (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Wireless board wiping head not found")
    return row


def bay(conn, code):
    row = conn.execute("SELECT * FROM board_bays WHERE code=%s", (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Board scan bay not found")
    return row


def pads(conn, code):
    return conn.execute(
        "SELECT * FROM wipe_pads WHERE head_code=%s ORDER BY revision DESC", (code,),
    ).fetchall()


def pad(conn, code, version, label):
    return conn.execute(
        """INSERT INTO wipe_pads (head_code,revision,label) VALUES (%s,%s,%s) RETURNING *""",
        (code, version, label),
    ).fetchone()
