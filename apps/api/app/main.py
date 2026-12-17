"""Panta Mitra API (DARE recovery engine). OpenAPI docs at /docs."""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from . import db as dbmod
from . import observability, realtime
from .config import get_settings
from .errors import plan_error_handler
from .routers import (
    admin,
    anomalies,
    auth,
    buyer,
    buyer_cart,
    cases,
    extract,
    farm,
    finance,
    fpo,
    fpo_ops,
    map,
    me,
    negotiation,
    notifications,
    payments_gateway,
    price_alerts,
    public,
    transporter,
    trust,
    uploads,
    whatsapp,
    workflow,
)
from .services.idempotency import IdempotencyMiddleware
from .services.plans import PlanError

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "geolocation=(self), camera=(), microphone=()",
    "Strict-Transport-Security": "max-age=63072000; includeSubDomains",
    "Cross-Origin-Opener-Policy": "same-origin",
}


@asynccontextmanager
async def lifespan(_: FastAPI):
    get_settings().check_production()
    await dbmod.connect()
    tasks = [asyncio.create_task(realtime.relay_forever())]
    if get_settings().run_jobs_in_api:
        from . import worker  # same idempotent, conditional jobs the separate worker runs
        tasks.append(asyncio.create_task(worker.run_forever()))
    yield
    for t in tasks:
        t.cancel()
    await dbmod.disconnect()


def create_app(*, with_lifespan: bool = True) -> FastAPI:
    s = get_settings()
    observability.setup_logging(s.log_json, s.log_level)
    observability.setup_sentry(s.sentry_dsn, s.env, s.release)
    app = FastAPI(title="Panta Mitra API", version="0.2.0", lifespan=lifespan if with_lifespan else None,
                  docs_url="/docs", openapi_url="/openapi.json")
    app.add_middleware(CORSMiddleware, allow_origins=s.cors_origins, allow_credentials=True,
                       allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
                       allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Client", "X-Request-ID", "If-None-Match"],
                       expose_headers=["X-Request-ID", "Idempotent-Replayed", "ETag"])

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        for k, v in SECURITY_HEADERS.items():
            response.headers.setdefault(k, v)
        return response

    observability.install(app)
    app.add_middleware(IdempotencyMiddleware)
    app.add_exception_handler(PlanError, plan_error_handler)
    for r in (public.router, auth.router, me.router, cases.router, buyer.router, notifications.router, fpo.router,
              uploads.router, finance.router, workflow.router, fpo_ops.router, trust.router, transporter.router,
              admin.router, negotiation.router, farm.router, buyer_cart.router, anomalies.router, map.router, extract.router, whatsapp.router, realtime.router,
              payments_gateway.router, price_alerts.router):
        app.include_router(r)
    from .whatsapp.api import bind_app
    bind_app(app)  # the WhatsApp channel calls this same app in-process, as the linked user
    return app


app = create_app()
