from fastapi import Request
from fastapi.responses import JSONResponse

from .services.plans import PlanError


async def plan_error_handler(_: Request, exc: PlanError) -> JSONResponse:
    return JSONResponse({"error": {"code": exc.code, "message": str(exc)}}, status_code=exc.status)
