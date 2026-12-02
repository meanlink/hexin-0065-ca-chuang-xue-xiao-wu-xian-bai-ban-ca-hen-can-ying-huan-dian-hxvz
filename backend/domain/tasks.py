from fastapi.encoders import jsonable_encoder
from core.errors import DomainError
from domain.findings import diagnose


def run(conn, kind, payload):
    if kind != "classify_ghost_texture":
        raise DomainError(400, "Worker action is unavailable")
    return jsonable_encoder(diagnose(conn, payload["ref"]))
