from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from core.jobs import enqueue
from domain.findings import finding
from domain.hardware import bay, head, pads
from domain.scans import ScanForm, capture, scan

router = APIRouter(tags=["Fixed-light board scans"])


@router.get("/heads/{code}")
def inventory(code: str, _user=Depends(allow())):
    with transaction() as conn:
        item = head(conn, code)
        return {**item, "scan_bay": bay(conn, item["bay_code"]), "pads": pads(conn, code)}


@router.post("/heads/{code}/scans", status_code=201)
def original_scan(code: str, form: ScanForm, _user=Depends(allow("operator"))):
    with transaction() as conn:
        return capture(conn, code, form)


@router.get("/scans/{ref}")
def raw(ref: str, _user=Depends(allow())):
    with transaction() as conn:
        return scan(conn, ref)


@router.post("/scans/{ref}/classify", status_code=202)
def queue(ref: str, _user=Depends(allow("operator"))):
    with transaction() as conn:
        scan(conn, ref)
        return enqueue(conn, "classify_ghost_texture", {"ref": ref})


@router.get("/scans/{ref}/classify")
def score(ref: str, _user=Depends(allow())):
    with transaction() as conn:
        return finding(conn, ref)
