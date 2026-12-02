from pydantic import BaseModel, ConfigDict, Field, model_validator
from psycopg.types.json import Jsonb

from core.errors import DomainError
from domain.hardware import bay, head, pads
from domain.texture import Grid

ORIENTATION_ALIASES = {
    "original": "original", "origin": "original", "first": "original",
    "before": "original", "0": "original", "0deg": "original",
    "原向": "original", "原图": "original",
    "turned": "turned", "rotated": "turned", "rotation": "turned",
    "second": "turned", "after": "turned", "90": "turned", "90deg": "turned",
    "90°": "turned", "转90": "turned", "转向": "turned", "转90度": "turned",
}


def normalize_orientation(value):
    if value is None:
        return None
    key = str(value).strip().lower().replace("°", "").replace(" ", "")
    return ORIENTATION_ALIASES.get(key, ORIENTATION_ALIASES.get(str(value).strip()))


class ScanForm(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="ignore")
    ref: str = Field(pattern=r"^[A-Z][A-Z0-9-]{2,29}$")
    light_profile: str = Field(min_length=2, max_length=40)
    grid: Grid
    orientation: str | None = Field(default=None, max_length=20)
    slot: str | None = Field(default=None, max_length=20)

    @model_validator(mode="before")
    @classmethod
    def _orientation_alias(cls, data):
        if isinstance(data, dict) and data.get("orientation") is None and data.get("slot"):
            data = dict(data)
            data["orientation"] = data["slot"]
        return data


def scan(conn, ref, lock=False):
    sql = "SELECT * FROM wipe_scans WHERE ref=%s"
    row = conn.execute(sql + (" FOR UPDATE" if lock else ""), (ref,)).fetchone()
    if row is None:
        raise DomainError(404, "Fixed-light scan not found")
    return row


def change(conn, ref):
    row = conn.execute("SELECT * FROM pad_swaps WHERE ref=%s", (ref,)).fetchone()
    if row is None:
        raise DomainError(404, "Wipe pad exchange not found")
    return row


def capture(conn, code, form, swap_ref=None):
    hardware = head(conn, code, lock=True)
    active = pads(conn, code)[0]
    fixture = bay(conn, hardware["bay_code"])
    if fixture["light_profile"] != form.light_profile:
        raise DomainError(409, "Retain the board bay's fixed lighting profile for comparable scans")
    orientation = normalize_orientation(form.orientation)
    if form.orientation is not None and orientation is None:
        raise DomainError(400, "orientation must be 'original' or 'turned'")
    if swap_ref is None and active["revision"] != 1 and orientation is None:
        raise DomainError(409, "Use the pad exchange's fixed-light rescan after replacement")
    if swap_ref is not None:
        record = change(conn, swap_ref)
        if active["revision"] != record["new_revision"]:
            raise DomainError(409, "Rescan requires the active replacement pad")
        if conn.execute("SELECT 1 FROM pad_check_receipts WHERE swap_ref=%s", (swap_ref,)).fetchone():
            raise DomainError(409, "The verified pad rescan is already approved")
    return conn.execute(
        """INSERT INTO wipe_scans (ref,head_code,revision,light_profile,grid,mode,orientation)
           VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
        (form.ref, code, active["revision"], form.light_profile, Jsonb(form.grid),
         "verification" if swap_ref else "initial", orientation),
    ).fetchone()
