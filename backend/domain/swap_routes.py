from fastapi import APIRouter, Depends, Response

from core.access import allow
from core.db import transaction
from core.errors import DomainError
from domain.scans import ScanForm, capture, change
from domain.swaps import SignForm, SwapForm, log, retry_swap_order, sign, swap

router = APIRouter(tags=["Pad exchange and rescans"])


@router.post("/heads/{code}/pad-swaps", status_code=201)
def exchange(code: str, form: SwapForm, response: Response,
             user=Depends(allow("operator"))):
    with transaction() as conn:
        row, status_code = swap(conn, code, form, user["username"])
        response.status_code = status_code
        return row


@router.get("/swaps/{ref}")
def history(ref: str, _user=Depends(allow())):
    with transaction() as conn:
        return log(conn, ref)


@router.get("/pad-swaps/{ref}")
def history_alias(ref: str, _user=Depends(allow())):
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


@router.post("/swaps/{ref}/retry", status_code=200)
@router.post("/swaps/{ref}/resubmit", status_code=200)
@router.post("/swaps/{ref}/retry-judgment", status_code=200)
def retry_order(ref: str, user=Depends(allow("operator"))):
    with transaction() as conn:
        order = retry_swap_order(conn, ref, user["username"])
    if order["state"] == "rejected":
        raise DomainError(409, order.get("message") or
                          "Pair verdict rejects this pad replacement; use the original pair")
    return order
