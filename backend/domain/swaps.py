from pydantic import BaseModel, ConfigDict, Field, model_validator

from core.errors import DomainError
from domain.findings import finding
from domain.hardware import head, pad, pads
from domain.pairs import get_pair, judge_pair, pair_log
from domain.scans import change, scan

REF_PATTERN = r"^[A-Z][A-Z0-9-]{2,29}$"
LABEL_PATTERN = r"^[A-Z][A-Z0-9-]{2,24}$"


class SwapForm(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="ignore")
    ref: str = Field(pattern=REF_PATTERN)
    scan_ref: str | None = Field(default=None, pattern=REF_PATTERN)
    pair_ref: str | None = Field(default=None, pattern=REF_PATTERN)
    label: str = Field(pattern=LABEL_PATTERN)

    @model_validator(mode="before")
    @classmethod
    def _aliases(cls, data):
        if not isinstance(data, dict):
            return data
        d = dict(data)
        pair_value = (
            d.get("pair_ref") or d.get("pair") or d.get("pair_id")
            or d.get("scan_pair_ref") or d.get("pair_code")
            or d.get("orientation_pair_ref") or d.get("orientation_pair")
            or d.get("scan_pair")
        )
        if isinstance(pair_value, dict):
            pair_value = pair_value.get("ref") or pair_value.get("pair_ref")
        if pair_value and not d.get("pair_ref"):
            d["pair_ref"] = pair_value
        scan_value = (
            d.get("scan_ref") or d.get("scan") or d.get("origin_scan_ref")
            or d.get("origin_scan")
        )
        if isinstance(scan_value, dict):
            scan_value = scan_value.get("ref")
        if scan_value and not d.get("scan_ref"):
            d["scan_ref"] = scan_value
        return d


class SignForm(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    scan_ref: str = Field(pattern=REF_PATTERN)


def _get_order(conn, ref, lock=False):
    sql = "SELECT * FROM pad_swaps WHERE ref=%s"
    row = conn.execute(sql + (" FOR UPDATE" if lock else ""), (ref,)).fetchone()
    if row is None:
        raise DomainError(404, "Wipe pad exchange not found")
    return row


def _check_open_receipt(conn, code, revision):
    if conn.execute(
        "SELECT 1 FROM pad_check_receipts WHERE head_code=%s AND revision=%s",
        (code, revision),
    ).fetchone():
        raise DomainError(409, "A signed training pad is closed")


def _insert_issued_swap(conn, *, form, code, old_revision, new_revision, actor,
                        pair=None, state="issued", message=None):
    pad(conn, code, new_revision, form.label)
    return conn.execute(
        """INSERT INTO pad_swaps
               (ref,origin_scan,head_code,old_revision,new_revision,changed_by,
                pair_ref,pair_version,turned_scan,label,state,message)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
        (form.ref, pair["original_scan_ref"] if pair else form.scan_ref,
         code, old_revision, new_revision, actor,
         pair["ref"] if pair else None, pair["version"] if pair else None,
         pair["turned_scan_ref"] if pair else None, form.label, state, message),
    ).fetchone()


def swap_legacy(conn, code, form, actor):
    """Original single-scan gate: a diagnosed horizontal current-pad scan issues at once."""
    head(conn, code, lock=True)
    active = pads(conn, code)[0]
    item = scan(conn, form.scan_ref)
    if (item["head_code"], item["revision"]) != (code, active["revision"]):
        raise DomainError(409, "Use a current-pad scan from this head")
    if finding(conn, item["ref"])["pattern"] != "horizontal":
        raise DomainError(409, "Only a diagnosed horizontal ghost strip justifies pad replacement")
    _check_open_receipt(conn, code, active["revision"])
    row = _insert_issued_swap(
        conn, form=form, code=code, old_revision=active["revision"],
        new_revision=active["revision"] + 1, actor=actor,
    )
    return row, 201


def swap_for_pair(conn, code, form, actor):
    """Pair-gated exchange.

    An eligible pair (horizontal grain followed the 90-degree pad turn) issues
    the new pad immediately.  A pair whose new judgment is still pending records
    the swap order as awaiting_judgment WITHOUT issuing a pad; the order is
    completed by :func:`retry_swap_order` (or re-POSTing the same ref).
    """
    head(conn, code, lock=True)
    pair = get_pair(conn, form.pair_ref, lock=True)
    if pair["head_code"] != code:
        raise DomainError(404, "Orientation pair not found for this head")
    active = pads(conn, code)[0]
    if pair["revision"] != active["revision"]:
        raise DomainError(409, "The pair was recorded against a different pad revision; "
                               "record a fresh pair on the current pad")
    if pair["status"] == "consumed":
        raise DomainError(409, "This orientation pair has already justified a pad exchange")
    open_order = conn.execute(
        """SELECT ref FROM pad_swaps
           WHERE head_code=%s AND state IN ('awaiting_judgment','judgment_failed')
           FOR UPDATE""", (code,),
    ).fetchone()
    if open_order is not None:
        raise DomainError(409, f"Swap order {open_order['ref']} is waiting for pair judgment; "
                               "retry that order before opening another")
    _check_open_receipt(conn, code, active["revision"])
    if form.scan_ref is not None and form.scan_ref not in (
        pair["original_scan_ref"], pair["turned_scan_ref"],
    ):
        raise DomainError(409, "scan_ref must be one of the pair's two orientation scans")

    if pair["verdict"] == "eligible":
        row = _insert_issued_swap(
            conn, form=form, code=code, old_revision=active["revision"],
            new_revision=active["revision"] + 1, actor=actor, pair=pair,
            message=pair["reason"],
        )
        conn.execute("UPDATE scan_pairs SET status='consumed' WHERE ref=%s", (pair["ref"],))
        return row, 201

    if pair["verdict"] == "ineligible":
        raise DomainError(409, pair["reason"] or
                          "The grain direction did not follow the pad turn; "
                          "pad replacement is not justified")

    # No usable new verdict yet (never judged, uncertain or failed): 换垫单先入账，等新判。
    row = conn.execute(
        """INSERT INTO pad_swaps
               (ref,origin_scan,head_code,old_revision,new_revision,changed_by,
                pair_ref,pair_version,turned_scan,label,state,message)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'awaiting_judgment',%s)
           RETURNING *""",
        (form.ref, pair["original_scan_ref"], code, active["revision"],
         active["revision"] + 1, actor, pair["ref"], pair["version"],
         pair["turned_scan_ref"], form.label,
         pair["reason"] or "Waiting for the shared-training direction verdict of the pair"),
    ).fetchone()
    return row, 202


def retry_swap_order(conn, ref, actor=None):
    """Re-run judgment on the order's original pair snapshot and issue the pad once.

    Retrying an already issued (or terminally rejected) order is idempotent and
    never creates a second pad revision.  Verdict outcomes are persisted on the
    order and returned; the HTTP layer maps a terminal ``rejected`` state to 409
    only after the surrounding transaction has committed.
    """
    order = _get_order(conn, ref, lock=True)
    head(conn, order["head_code"], lock=True)
    order = _get_order(conn, ref, lock=True)
    if order["state"] in ("issued", "rejected") or not order["pair_ref"]:
        return order

    pair = get_pair(conn, order["pair_ref"], lock=True)
    version = order["pair_version"] or pair["version"]
    result = judge_pair(conn, order["pair_ref"], version=version)

    if result["verdict"] == "eligible":
        active = pads(conn, order["head_code"])[0]
        if active["revision"] != order["old_revision"]:
            raise DomainError(409, "The head's active pad revision moved; the order cannot issue")
        _check_open_receipt(conn, order["head_code"], order["old_revision"])
        label = order["label"] or f"PAD-{ref}"
        # The state guard above makes this the single pad issuance for the order.
        pad(conn, order["head_code"], order["new_revision"], label)
        row = conn.execute(
            "UPDATE pad_swaps SET state='issued', message=%s WHERE ref=%s RETURNING *",
            (result["reason"], ref),
        ).fetchone()
        conn.execute("UPDATE scan_pairs SET status='consumed' WHERE ref=%s", (pair["ref"],))
        return row

    if result["verdict"] == "ineligible":
        # Persist the terminal rejection inside this transaction; the route
        # turns it into a 409 after commit so the state is not rolled back.
        return conn.execute(
            "UPDATE pad_swaps SET state='rejected', message=%s WHERE ref=%s RETURNING *",
            (result["reason"], ref),
        ).fetchone()

    conn.execute(
        "UPDATE pad_swaps SET state='judgment_failed', message=%s WHERE ref=%s",
        (result["reason"], ref),
    )
    return _get_order(conn, ref)


def swap(conn, code, form, actor):
    """Create a swap order, or retry an existing one with the same client ref."""
    existing = conn.execute("SELECT * FROM pad_swaps WHERE ref=%s", (form.ref,)).fetchone()
    if existing is not None:
        if existing["head_code"] != code:
            raise DomainError(409, "Swap reference belongs to another head")
        row = retry_swap_order(conn, form.ref, actor)
        status_code = 409 if row["state"] == "rejected" else 200
        return row, status_code
    if form.pair_ref is not None:
        return swap_for_pair(conn, code, form, actor)
    if form.scan_ref is None:
        raise DomainError(422, "Provide pair_ref for the orientation-pair flow or scan_ref "
                              "for the original single-scan flow")
    return swap_legacy(conn, code, form, actor)


def log(conn, ref):
    row = change(conn, ref)
    observations = conn.execute(
        """SELECT w.ref,w.light_profile,f.pattern,f.posterior,f.direction
           FROM wipe_scans w
           LEFT JOIN ghost_findings f ON f.scan_ref=w.ref WHERE w.head_code=%s AND w.revision=%s
             AND w.mode='verification' ORDER BY w.ref""", (row["head_code"], row["new_revision"]),
    ).fetchall()
    receipt = conn.execute("SELECT * FROM pad_check_receipts WHERE swap_ref=%s", (ref,)).fetchone()
    pair_info = None
    if row["pair_ref"]:
        # Show exactly the two images and directions bound to this swap order.
        pair_info = pair_log(conn, row["pair_ref"], version=row["pair_version"])
    return {**row, "rescans": observations, "receipt": receipt, "pair": pair_info}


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
