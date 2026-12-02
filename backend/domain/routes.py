from fastapi import APIRouter
from domain import scan_routes, swap_routes

router = APIRouter()
router.include_router(scan_routes.router)
router.include_router(swap_routes.router)
