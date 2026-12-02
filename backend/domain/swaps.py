from pydantic import BaseModel, ConfigDict, Field

from core.errors import DomainError
from domain.findings import finding
from domain.hardware import head, pad, pads
from domain.scans import change, scan


class SwapForm(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    ref: str = Field(pattern=r"^[A-Z][A-Z0-9-]{2,29}$")
    scan_ref: str = Field(pattern=r"^[A-Z][A-Z0-9-]{2,29}$")
    label: str = Field(pattern=r"^[A-Z][A-Z0-9-]{2,24}$")


class SignForm(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    scan_ref: str = Field(pattern=r"^[A-Z][A-Z0-9-]{2,29}$")


def swap(conn, code, form, actor):
    head(conn, code, lock=True)
    active = pads(conn, code)[0]
    item = scan(conn, form.scan_ref)
    if (item["head_code"], item["revision"]) != (code, active["revision"]):
        raise DomainError(409, "Use a current-pad scan from this head")
    if finding(conn, item["ref"])["pattern"] != "horizontal":
        raise DomainError(409, "Only a diagnosed horizontal ghost strip justifies pad replacement")
    if conn.execute(
        """SELECT 1 FROM pad_check_receipts WHERE head_code=%s AND revision=%s""",
        (code, active["revision"]),
    ).fetchone():
        raise DomainError(409, "A signed training pad is closed")
    pad(conn, code, active["revision"] + 1, form.label)
    return conn.execute(
        """INSERT INTO pad_swaps (ref,origin_scan,head_code,old_revision,new_revision,changed_by)
           VALUES (%s,%s,%s,%s,%s,%s) RETURNING *""",
        (form.ref, item["ref"], code, active["revision"], active["revision"] + 1, actor),
    ).fetchone()


def log(conn, ref):
    row = change(conn, ref)
    observations = conn.execute(
        """SELECT w.ref,w.light_profile,f.pattern,f.posterior FROM wipe_scans w
           LEFT JOIN ghost_findings f ON f.scan_ref=w.ref WHERE w.head_code=%s AND w.revision=%s
             AND w.mode='verification' ORDER BY w.ref""", (row["head_code"], row["new_revision"]),
    ).fetchall()
    receipt = conn.execute("SELECT * FROM pad_check_receipts WHERE swap_ref=%s", (ref,)).fetchone()
    return {**row, "rescans": observations, "receipt": receipt}


def sign(conn, ref, scan_ref, actor):
    replacement = change(conn, ref)
    head(conn, replacement["head_code"], lock=True)
    active = pads(conn, replacement["head_code"])[0]
    item = scan(conn, scan_ref)
    if (item["mode"], item["head_code"], item["revision"]) != (
        "verification", replacement["head_code"], replacement["new_revision"],
    ) or active["revision"] != replacement["new_revision"]:
        raise DomainError(409, "Use the rescan tied to this active replacement pad")
    if finding(conn, scan_ref)["pattern"] != "clear":
        raise DomainError(409, "A clear fixed-light rescan is required before approval")
    return conn.execute(
        """INSERT INTO pad_check_receipts (swap_ref,head_code,revision,scan_ref,checked_by)
           VALUES (%s,%s,%s,%s,%s) RETURNING *""",
        (ref, item["head_code"], item["revision"], scan_ref, actor),
    ).fetchone()
