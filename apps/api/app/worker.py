"""Background worker (Render background worker: `python -m app.worker run`).

  python -m app.worker sync-prices   one AGMARKNET sync, then exit
  python -m app.worker run           nightly price sync + lifecycle jobs every 30 s, forever
  python -m app.worker jobs          one pass of the lifecycle jobs (lapse, expiry, auto-ack, outbox), then exit
"""
from __future__ import annotations

import asyncio
import logging
import sys
from datetime import timedelta

from .config import get_settings
from .db import connect, disconnect
from .models import AuditLog, utcnow
from .services import workflow
from .services.prices import sync_agmarknet

log = logging.getLogger("harvest.worker")


async def sync_once() -> dict:
    report = await sync_agmarknet()
    await AuditLog(actorId=None, action="prices.synced", entity="mandi_prices", entityId="agmarknet", after=report).insert()
    log.info("price sync: %s", report)
    return report


def seconds_until(hour_utc: int, now=None) -> float:
    now = now or utcnow()
    nxt = now.replace(hour=hour_utc, minute=0, second=0, microsecond=0)
    if nxt <= now:
        nxt += timedelta(days=1)
    return (nxt - now).total_seconds()


async def last_sync_at():
    last = await AuditLog.find(AuditLog.action == "prices.synced").sort(-AuditLog.at).first_or_none()
    return last.at if last else None


async def catch_up_if_stale(now=None) -> dict | None:
    """Free hosting sleeps the API, so the nightly slot is often missed. On start, sync at once when the
    last attempt is older than PRICE_SYNC_STALE_HOURS. Returns the report, or None when no sync was due."""
    s = get_settings()
    if not s.data_gov_api_key:
        return None
    now = now or utcnow()
    last = await last_sync_at()
    if last is not None:
        last = last if last.tzinfo else last.replace(tzinfo=now.tzinfo)
        if now - last < timedelta(hours=s.price_sync_stale_hours):
            return None
    return await sync_once()


async def prices_forever() -> None:
    s = get_settings()
    try:
        await catch_up_if_stale()
    except Exception:
        log.exception("start-up price sync failed")
    while True:
        await asyncio.sleep(seconds_until(s.price_sync_hour_utc))
        try:
            await sync_once()
        except Exception:  # keep the worker alive; the next night retries
            log.exception("price sync failed")


async def jobs_forever(every_s: float = 30.0) -> None:
    """Lifecycle jobs: lapse unconfirmed buyers, expire offers/cases, auto-acknowledge, drain the outbox.
    Each job is idempotent and conditional, so two workers running at once cannot double-apply a change."""
    while True:
        try:
            report = await workflow.run_periodic()
            report["whatsapp"] = await _whatsapp_sweep()
            from .routers.price_alerts import check_price_alerts
            report["priceAlerts"] = await check_price_alerts()
            if any(any(v.values()) if isinstance(v, dict) else v for v in report.values()):
                log.info("jobs: %s", report)
        except Exception:
            log.exception("lifecycle jobs failed")
        await asyncio.sleep(every_s)


async def _whatsapp_sweep() -> int:
    """WhatsApp messages stored by the webhook but not processed (the API restarted mid-way)."""
    from .config import get_settings
    if get_settings().whatsapp_provider == "none":
        return 0
    from .routers.whatsapp import sweep
    from .whatsapp import api
    if api._app is None:  # separate worker process: the channel calls the API in-process, so build it here
        from .main import create_app
        api.bind_app(create_app(with_lifespan=False))
    return await sweep()


async def run_forever() -> None:
    await asyncio.gather(prices_forever(), jobs_forever())


async def main(cmd: str) -> None:
    await connect()
    try:
        if cmd == "sync-prices":
            print(await sync_once())
        elif cmd == "jobs":
            print(await workflow.run_periodic())
        elif cmd == "run":
            await run_forever()
        else:
            raise SystemExit(__doc__)
    finally:
        await disconnect()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else ""))
