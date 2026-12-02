"""Orientation pairs for pad replacement.

A single horizontal finding can be produced by an old board scratch as well as
by the wiping pad.  Before a pad exchange the operator records, on the same
board surface and under the same grazing light and with the same pad, two
scans: one in the pad's original orientation and one after turning the pad by
90 degrees.  Both grids are judged by ONE fitted forest; the transverse grain
must flip from horizontal to vertical together with the pad.
"""
from hashlib import sha256
import json

from pydantic import BaseModel, ConfigDict, Field, model_validator
from psycopg.types.json import Jsonb

from core.errors import DomainError
from domain.forest import build_model, predict
from domain.hardware import bay, head, pads
from domain.scans import normalize_orientation, scan
from domain.texture import Grid, grain_direction

REF_PATTERN = r"^[A-Z][A-Z0-9-]{2,29}$"
SLOTS = ("original", "turned")


class ShotForm(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="ignore")
    ref: str = Field(pattern=REF_PATTERN)
    light_profile: str | None = Field(default=None, min_length=2, max_length=40)
    grid: Grid
    orientation: str | None = Field(default=None, max_length=20)
    slot: str | None = Field(default=None, max_length=20)


class PairCreateForm(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="ignore")
    ref: str = Field(pattern=REF_PATTERN)
    head_code: str | None = Field(default=None, pattern=r"^[A-Z][A-Z0-9-]{1,39}$")
    light_profile: str | None = Field(default=None, min_length=2, max_length=40)
    original: ShotForm | None = None
    turned: ShotForm | None = None
    original_scan_ref: str | None = Field(default=None, pattern=REF_PATTERN)
    turned_scan_ref: str | None = Field(default=None, pattern=REF_PATTERN)

    @model_validator(mode="before")
    @classmethod
    def _normalize(cls, data):
        if not isinstance(data, dict):
            return data
        d = dict(data)
        if d.get("head_code") is None:
            for key in ("head", "head_ref", "device"):
                if isinstance(d.get(key), str):
                    d["head_code"] = d[key]
                    break
        if d.get("light_profile") is None and isinstance(d.get("light"), str):
            d["light_profile"] = d["light"]

        embedded_aliases = {
            "original": ("original_shot", "origin", "first", "image_original", "before", "shot_original"),
            "turned": ("turned_shot", "rotated", "rotation", "second", "image_turned",
                       "after", "rotated_90", "turned_90"),
        }
        for slot, aliases in embedded_aliases.items():
            if d.get(slot) is None:
                for alias in aliases:
                    if isinstance(d.get(alias), dict):
                        d[slot] = d[alias]
                        break

        ref_aliases = {
            "original_scan_ref": ("original_ref", "origin_scan_ref", "first_scan_ref",
                                 "scan_ref_original", "original_scan", "origin_scan"),
            "turned_scan_ref": ("turned_ref", "rotated_scan_ref", "second_scan_ref",
                                "scan_ref_turned", "turned_scan", "rotated_scan"),
        }
        for canonical, aliases in ref_aliases.items():
            if d.get(canonical) is None:
                for alias in aliases:
                    value = d.get(alias)
                    if isinstance(value, str):
                        d[canonical] = value
                        break

        images = (d.get("images") or d.get("shots") or d.get("scans")
                  or d.get("scan_refs") or d.get("pair_scans") or d.get("refs"))
        if isinstance(images, list) and len(images) == 2:
            for item, slot in zip(images, SLOTS):
                if isinstance(item, dict):
                    shot = dict(item)
                    shot.setdefault("orientation", slot)
                    if d.get(slot) is None and not d.get(f"{slot}_scan_ref"):
                        d[slot] = shot
                elif isinstance(item, str):
                    d.setdefault(f"{slot}_scan_ref", item)
        return d


class SupplementForm(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="ignore")
    ref: str = Field(pattern=REF_PATTERN)
    light_profile: str = Field(min_length=2, max_length=40)
    grid: Grid
    slot: str | None = Field(default=None, max_length=20)
    orientation: str | None = Field(default=None, max_length=20)
    replace: str | None = Field(default=None, max_length=20)
    target: str | None = Field(default=None, max_length=20)
    position: str | None = Field(default=None, max_length=20)
    side: str | None = Field(default=None, max_length=20)
    angle: str | None = Field(default=None, max_length=20)

    @model_validator(mode="before")
    @classmethod
    def _normalize(cls, data):
        if not isinstance(data, dict):
            return data
        d = dict(data)
        shot = d.get("shot") or d.get("image") or d.get("scan")
        if isinstance(shot, dict):
            for key in ("ref", "light_profile", "grid"):
                if d.get(key) is None and shot.get(key) is not None:
                    d[key] = shot[key]
            if d.get("slot") is None:
                d["slot"] = shot.get("slot") or shot.get("orientation")
        if d.get("slot") is None and d.get("orientation") is not None:
            d["slot"] = d["orientation"]
        return d

    def resolved_slot(self) -> str | None:
        for value in (self.slot, self.orientation, self.replace, self.target,
                      self.position, self.side, self.angle):
            slot = normalize_orientation(value)
            if slot is not None:
                return slot
        return None


def get_pair(conn, ref, lock=False):
    sql = "SELECT * FROM scan_pairs WHERE ref=%s"
    row = conn.execute(sql + (" FOR UPDATE" if lock else ""), (ref,)).fetchone()
    if row is None:
        raise DomainError(404, "Orientation scan pair not found")
    return row


def _assert_same_light(fixture_profile, profile):
    if fixture_profile != profile:
        raise DomainError(
            409, "Retain the board bay's fixed lighting profile for comparable orientation scans",
        )


def _insert_pair_scan(conn, code, revision, shot: ShotForm, slot: str, light_profile: str):
    existing = conn.execute("SELECT 1 FROM wipe_scans WHERE ref=%s", (shot.ref,)).fetchone()
    if existing:
        raise DomainError(409, f"Scan ref {shot.ref} already exists")
    return conn.execute(
        """INSERT INTO wipe_scans
               (ref,head_code,revision,light_profile,grid,mode,orientation)
           VALUES (%s,%s,%s,%s,%s,'initial',%s) RETURNING *""",
        (shot.ref, code, revision, light_profile, Jsonb(shot.grid), slot),
    ).fetchone()


def _resolve_shot(conn, code, active_revision, fixture_profile, form: PairCreateForm, slot: str):
    embedded = getattr(form, slot)
    ref_field = f"{slot}_scan_ref"
    existing_ref = getattr(form, ref_field)
    if embedded is not None and existing_ref is not None:
        raise DomainError(422, f"Provide either the {slot} shot grid or its scan ref, not both")
    if embedded is not None:
        if normalize_orientation(embedded.orientation or embedded.slot) not in (None, slot):
            raise DomainError(422, f"The embedded {slot} shot is marked with a different orientation")
        profile = embedded.light_profile or form.light_profile or fixture_profile
        _assert_same_light(fixture_profile, profile)
        return _insert_pair_scan(conn, code, active_revision, embedded, slot, profile)
    if existing_ref is not None:
        item = scan(conn, existing_ref, lock=True)
        if (item["head_code"], item["revision"]) != (code, active_revision):
            raise DomainError(409, f"The {slot} scan must come from this head's current pad")
        _assert_same_light(fixture_profile, item["light_profile"])
        if form.light_profile is not None:
            _assert_same_light(fixture_profile, form.light_profile)
        if item["mode"] != "initial":
            raise DomainError(409, "Orientation pair shots must be pre-exchange initial scans")
        if item["orientation"] != slot:
            conn.execute("UPDATE wipe_scans SET orientation=%s WHERE ref=%s", (slot, existing_ref))
            item = conn.execute("SELECT * FROM wipe_scans WHERE ref=%s", (existing_ref,)).fetchone()
        return item
    raise DomainError(422, f"The pair needs both the original and the 90-degree turned {slot} shot")


def create_pair(conn, code, form: PairCreateForm, actor: str):
    head_row = head(conn, code, lock=True)
    active = pads(conn, code)[0]
    fixture = bay(conn, head_row["bay_code"])
    original = _resolve_shot(conn, code, active["revision"], fixture["light_profile"], form, "original")
    turned = _resolve_shot(conn, code, active["revision"], fixture["light_profile"], form, "turned")
    if original["ref"] == turned["ref"]:
        raise DomainError(409, "The original and turned shots must be two distinct scans")
    for scan_ref in (original["ref"], turned["ref"]):
        linked = conn.execute(
            "SELECT 1 FROM scan_pairs WHERE original_scan_ref=%s OR turned_scan_ref=%s",
            (scan_ref, scan_ref),
        ).fetchone()
        if linked:
            raise DomainError(409, "A scan cannot belong to more than one orientation pair")
    conn.execute(
        """INSERT INTO scan_pairs
               (ref,head_code,revision,light_profile,original_scan_ref,turned_scan_ref,
                version,status,created_by)
           VALUES (%s,%s,%s,%s,%s,%s,1,'active',%s) RETURNING *""",
        (form.ref, code, active["revision"], fixture["light_profile"],
         original["ref"], turned["ref"], actor),
    ).fetchone()
    conn.execute(
        """INSERT INTO scan_pair_versions
               (pair_ref,version,original_scan_ref,turned_scan_ref,change_kind,changed_by)
           VALUES (%s,1,%s,%s,'created',%s)""",
        (form.ref, original["ref"], turned["ref"], actor),
    )
    return pair_log(conn, form.ref)


def _finding_brief(conn, scan_ref):
    row = conn.execute("SELECT * FROM ghost_findings WHERE scan_ref=%s", (scan_ref,)).fetchone()
    if row is None:
        return None
    return {
        "scan_ref": row["scan_ref"],
        "pattern": row["pattern"],
        "posterior": float(row["posterior"]),
        "direction": row["direction"],
        "metrics": row["patches"],
        "training_run": row["training_run"],
        "fingerprint": row["fingerprint"],
    }


def pair_log(conn, ref, version=None):
    pair = get_pair(conn, ref)
    if version is None:
        version = pair["version"]
        original_ref, turned_ref = pair["original_scan_ref"], pair["turned_scan_ref"]
    else:
        version_row = conn.execute(
            "SELECT * FROM scan_pair_versions WHERE pair_ref=%s AND version=%s", (ref, version),
        ).fetchone()
        if version_row is None:
            raise DomainError(404, "Pair version not found")
        original_ref, turned_ref = version_row["original_scan_ref"], version_row["turned_scan_ref"]
    shots = {}
    for slot, scan_ref in (("original", original_ref), ("turned", turned_ref)):
        shots[slot] = {"scan": scan(conn, scan_ref), "finding": _finding_brief(conn, scan_ref)}
    versions = conn.execute(
        """SELECT version,change_kind,replaced_slot,original_scan_ref,turned_scan_ref,
                  changed_by,changed_at
           FROM scan_pair_versions WHERE pair_ref=%s ORDER BY version""", (ref,),
    ).fetchall()
    swap_orders = conn.execute(
        """SELECT ref,state,pair_version,old_revision,new_revision,turned_scan,message
           FROM pad_swaps WHERE pair_ref=%s ORDER BY ref""", (ref,),
    ).fetchall()
    return {
        **pair,
        "view_version": version,
        "shots": shots,
        "versions": versions,
        "swap_orders": swap_orders,
    }


def _upsert_pair_finding(conn, scan_ref, pattern, confidence, metrics, direction,
                         library_count, fingerprint, training_run):
    conn.execute(
        """INSERT INTO ghost_findings
               (scan_ref,pattern,posterior,patches,library_count,fingerprint,direction,training_run)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
           ON CONFLICT (scan_ref) DO UPDATE SET
               pattern=EXCLUDED.pattern,
               posterior=EXCLUDED.posterior,
               patches=EXCLUDED.patches,
               library_count=EXCLUDED.library_count,
               fingerprint=EXCLUDED.fingerprint,
               direction=EXCLUDED.direction,
               training_run=EXCLUDED.training_run""",
        (scan_ref, pattern, confidence, Jsonb(metrics), library_count,
         fingerprint, direction, training_run),
    )


def judge_pair(conn, ref, version=None):
    """Judge both pair images with one shared forest fit.

    Returns a JSON-safe verdict payload and persists per-scan findings plus the
    pair-level verdict.  When ``version`` names a historical pair composition
    (used by swap-order retry on the original pair), the current pair row is
    left untouched.
    """
    pair = get_pair(conn, ref, lock=True)
    current_version = pair["version"]
    if version is None:
        version = current_version
        original_ref, turned_ref = pair["original_scan_ref"], pair["turned_scan_ref"]
    else:
        version_row = conn.execute(
            "SELECT * FROM scan_pair_versions WHERE pair_ref=%s AND version=%s", (ref, version),
        ).fetchone()
        if version_row is None:
            raise DomainError(404, "Pair version not found")
        original_ref, turned_ref = version_row["original_scan_ref"], version_row["turned_scan_ref"]

    original_grid = scan(conn, original_ref)["grid"]
    turned_grid = scan(conn, turned_ref)["grid"]
    library = conn.execute(
        "SELECT * FROM texture_examples ORDER BY ref LIMIT 200",
    ).fetchall()
    model = build_model(library)  # the single shared training run for both images
    o_label, o_conf, o_metrics = predict(model, original_grid)
    t_label, t_conf, t_metrics = predict(model, turned_grid)
    o_direction = grain_direction(o_metrics)
    t_direction = grain_direction(t_metrics)

    fingerprint = sha256(json.dumps(
        {
            "forest": {"n_estimators": 80, "max_depth": 5, "random_state": 441},
            "library": [(row["ref"], row["pattern"], row["grid"]) for row in library],
            "pair_ref": ref, "version": version,
            "original_scan": original_ref, "turned_scan": turned_ref,
            "original_grid": original_grid, "turned_grid": turned_grid,
        },
        sort_keys=True, default=str,
    ).encode()).hexdigest()
    training_run = fingerprint

    _upsert_pair_finding(conn, original_ref, o_label, o_conf, o_metrics, o_direction,
                         len(library), fingerprint, training_run)
    _upsert_pair_finding(conn, turned_ref, t_label, t_conf, t_metrics, t_direction,
                         len(library), fingerprint, training_run)

    if o_direction == "horizontal" and t_direction == "vertical":
        verdict = "eligible"
        reason = "原向横纹随擦垫转过90度后在固定扫光画面中变为纵向纹向，横纹跟着擦垫转向，准予换垫"
    elif o_direction == "none" or t_direction == "none":
        verdict = "uncertain"
        reason = "两图纹向的方向性特征不足，判纹失败，请用原配对重试"
    elif o_direction == t_direction:
        verdict = "ineligible"
        reason = (f"两图判出的纹向均为 {o_direction}，划痕不随擦垫转向，"
                  "应为板面旧划痕而非擦垫横纹，不准换垫")
    else:
        verdict = "ineligible"
        reason = "两图纹向的转向关系与“原向横纹、转90度后换向”的前提不符，不准换垫"

    if version == current_version:
        conn.execute(
            """UPDATE scan_pairs
               SET status=%s, verdict=%s, reason=%s, training_fingerprint=%s, judged_at=now()
               WHERE ref=%s""",
            (verdict, verdict, reason, fingerprint, ref),
        )

    return {
        "pair_ref": ref,
        "version": version,
        "training_run": training_run,
        "verdict": verdict,
        "reason": reason,
        "original": {
            "scan_ref": original_ref, "pattern": o_label, "posterior": o_conf,
            "direction": o_direction, "metrics": o_metrics,
        },
        "turned": {
            "scan_ref": turned_ref, "pattern": t_label, "posterior": t_conf,
            "direction": t_direction, "metrics": t_metrics,
        },
    }


def supplement_pair(conn, ref, form: SupplementForm, actor: str):
    """Replace exactly one shot of the pair; the old composition loses eligibility."""
    pair = get_pair(conn, ref)
    head_row = head(conn, pair["head_code"], lock=True)
    pair = get_pair(conn, ref, lock=True)
    active = pads(conn, pair["head_code"])[0]
    if active["revision"] != pair["revision"]:
        raise DomainError(409, "The pair was recorded against a pad revision that is no longer active")
    fixture = bay(conn, head_row["bay_code"])
    _assert_same_light(fixture["light_profile"], form.light_profile)

    orders = conn.execute(
        "SELECT ref,state FROM pad_swaps WHERE pair_ref=%s", (ref,),
    ).fetchall()
    for order in orders:
        if order["state"] == "issued":
            raise DomainError(409, "换垫单已领垫入账，补拍退回：该配对不再接受替换")
        if order["state"] in ("awaiting_judgment", "judgment_failed"):
            raise DomainError(409, f"换垫单 {order['ref']} 正在等待新判，请先重试该换垫单")
    if pair["status"] == "consumed":
        raise DomainError(409, "该配对已完成换垫，补拍退回")

    slot = form.resolved_slot()
    if slot is None:
        raise DomainError(422, "补拍必须指定只替换哪一张：orientation/slot 为 original 或 turned")
    if conn.execute("SELECT 1 FROM wipe_scans WHERE ref=%s", (form.ref,)).fetchone():
        raise DomainError(409, f"Scan ref {form.ref} already exists")

    conn.execute(
        """INSERT INTO wipe_scans
               (ref,head_code,revision,light_profile,grid,mode,orientation)
           VALUES (%s,%s,%s,%s,%s,'initial',%s) RETURNING ref""",
        (form.ref, pair["head_code"], pair["revision"], form.light_profile,
         Jsonb(form.grid), slot),
    )

    new_version = pair["version"] + 1
    if slot == "original":
        new_original, new_turned = form.ref, pair["turned_scan_ref"]
    else:
        new_original, new_turned = pair["original_scan_ref"], form.ref

    # 旧配对的判定资格即刻作废：清空当前判定，等待新配对的同次训练新判。
    conn.execute(
        """UPDATE scan_pairs
           SET original_scan_ref=%s, turned_scan_ref=%s, version=%s,
               status='active', verdict=NULL, reason=NULL, training_fingerprint=NULL,
               judged_at=NULL, replaced_slot=%s
           WHERE ref=%s""",
        (new_original, new_turned, new_version, slot, ref),
    )
    conn.execute(
        """INSERT INTO scan_pair_versions
               (pair_ref,version,original_scan_ref,turned_scan_ref,change_kind,replaced_slot,changed_by)
           VALUES (%s,%s,%s,%s,'supplement',%s,%s)""",
        (ref, new_version, new_original, new_turned, slot, actor),
    )
    return pair_log(conn, ref)
