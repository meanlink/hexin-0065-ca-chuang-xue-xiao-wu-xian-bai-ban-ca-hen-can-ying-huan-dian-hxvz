from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain.scans import ScanForm, capture, change
from domain.swaps import SignForm, SwapForm, log, sign, swap

router = APIRouter(tags=["Pad exchange and rescans"])


@router.post("/heads/{code}/pad-swaps", status_code=201)
def exchange(code: str, form: SwapForm, user=Depends(allow("operator"))):
    with transaction() as conn:
        return swap(conn, code, form, user["username"])


@router.get("/swaps/{ref}")
def history(ref: str, _user=Depends(allow())):
    with transaction() as conn:
        return log(conn, ref)


@router.post("/swaps/{ref}/rescans", status_code=201)
def new_scan(ref: str, form: ScanForm, _user=Depends(allow("operator"))):
    with transaction() as conn:
        return capture(conn, change(conn, ref)["head_code"], form, ref)


@router.post("/swaps/{ref}/sign", status_code=201)
def verify_pad(ref: str, form: SignForm, user=Depends(allow("admin"))):
    with transaction() as conn:
        return sign(conn, ref, form.scan_ref, user["username"])
