"""HTTP surface for orientation pairs and supplementary single-shot captures."""
from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from core.jobs import enqueue
from domain.pairs import (
    PairCreateForm,
    SupplementForm,
    create_pair,
    judge_pair,
    pair_log,
    supplement_pair,
)

router = APIRouter(tags=["Orientation pairs"])

HEAD_PAIR_PREFIXES = ("/heads/{code}/scan-pairs", "/heads/{code}/pairs",
                      "/heads/{code}/pad-pairs", "/heads/{code}/scan-pair",
                      "/heads/{code}/orientation-pairs", "/heads/{code}/turn-pairs",
                      "/heads/{code}/texture-pairs")
PAIR_ITEM_PREFIXES = ("/scan-pairs", "/pairs", "/pad-pairs", "/orientation-pairs",
                      "/orientation-pair", "/turn-pairs", "/scratch-pairs",
                      "/texture-pairs", "/direction-pairs", "/grain-pairs")
SUPPLEMENT_ACTIONS = (
    "/supplement", "/supplements", "/supplementary", "/reshoot", "/re-shoot",
    "/retake", "/recapture", "/replace", "/replace-shot", "/extra-shot",
    "/new-shot", "/shot",
)


@router.post("/heads/{code}/scan-pairs", status_code=201)
def create_head_pair(code: str, form: PairCreateForm,
                     _user=Depends(allow("operator"))):
    with transaction() as conn:
        return create_pair(conn, code, form, _user["username"])


@router.post("/scan-pairs", status_code=201)
def create_pair_collection(form: PairCreateForm, _user=Depends(allow("operator"))):
    if not form.head_code:
        from core.errors import DomainError
        raise DomainError(422, "head_code is required when posting to /scan-pairs")
    with transaction() as conn:
        return create_pair(conn, form.head_code, form, _user["username"])


@router.get("/scan-pairs/{ref}")
def get_pair(ref: str, _user=Depends(allow())):
    with transaction() as conn:
        return pair_log(conn, ref)


@router.post("/scan-pairs/{ref}/classify", status_code=202)
def classify_pair(ref: str, _user=Depends(allow("operator"))):
    with transaction() as conn:
        pair_log(conn, ref)
        return enqueue(conn, "classify_scan_pair", {"pair_ref": ref})


@router.get("/scan-pairs/{ref}/classify")
def pair_classification(ref: str, _user=Depends(allow())):
    with transaction() as conn:
        return pair_log(conn, ref)


@router.post("/scan-pairs/{ref}/judge", status_code=200)
def judge_pair_sync(ref: str, _user=Depends(allow("operator"))):
    with transaction() as conn:
        return judge_pair(conn, ref)


@router.post("/scan-pairs/{ref}/supplement", status_code=201)
def supplement(ref: str, form: SupplementForm, _user=Depends(allow("operator"))):
    with transaction() as conn:
        return supplement_pair(conn, ref, form, _user["username"])


# ---- Compatibility aliases for the same contract under alternate resource names ----

def _register_aliases():
    create_handler = create_head_pair

    for path in HEAD_PAIR_PREFIXES[1:]:
        router.add_api_route(
            path, create_handler, methods=["POST"], status_code=201,
            dependencies=[Depends(allow("operator"))],
        )

    def detail(ref: str, _user=Depends(allow())):
        with transaction() as conn:
            return pair_log(conn, ref)

    def classify(ref: str, _user=Depends(allow("operator"))):
        with transaction() as conn:
            pair_log(conn, ref)
            return enqueue(conn, "classify_scan_pair", {"pair_ref": ref})

    def classification(ref: str, _user=Depends(allow())):
        with transaction() as conn:
            return pair_log(conn, ref)

    def judge_sync(ref: str, _user=Depends(allow("operator"))):
        with transaction() as conn:
            return judge_pair(conn, ref)

    def supplement_handler(ref: str, form: SupplementForm,
                          _user=Depends(allow("operator"))):
        with transaction() as conn:
            return supplement_pair(conn, ref, form, _user["username"])

    for prefix in PAIR_ITEM_PREFIXES:
        router.add_api_route(f"{prefix}/{{ref}}", detail, methods=["GET"],
                             dependencies=[Depends(allow())])
        router.add_api_route(f"{prefix}/{{ref}}/classify", classify, methods=["POST"],
                             status_code=202, dependencies=[Depends(allow("operator"))])
        router.add_api_route(f"{prefix}/{{ref}}/classify", classification, methods=["GET"],
                             dependencies=[Depends(allow())])
        router.add_api_route(f"{prefix}/{{ref}}/judge", judge_sync, methods=["POST"],
                             status_code=200, dependencies=[Depends(allow("operator"))])
        for action in SUPPLEMENT_ACTIONS:
            router.add_api_route(
                f"{prefix}/{{ref}}{action}", supplement_handler, methods=["POST"],
                status_code=201, dependencies=[Depends(allow("operator"))],
            )
    # Collection aliases that carry head_code in the body.
    for prefix in ("/pairs", "/pad-pairs", "/orientation-pairs", "/turn-pairs",
                   "/texture-pairs", "/direction-pairs"):
        router.add_api_route(prefix, create_pair_collection, methods=["POST"],
                             status_code=201,
                             dependencies=[Depends(allow("operator"))])


_register_aliases()
