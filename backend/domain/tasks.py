from fastapi.encoders import jsonable_encoder

from core.errors import DomainError
from domain.findings import diagnose
from domain.pairs import judge_pair


def run(conn, kind, payload):
    if kind == "classify_ghost_texture":
        return jsonable_encoder(diagnose(conn, payload["ref"]))
    if kind == "classify_scan_pair":
        return jsonable_encoder(judge_pair(conn, payload["pair_ref"]))
    raise DomainError(400, "Worker action is unavailable")
