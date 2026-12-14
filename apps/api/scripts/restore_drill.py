"""Backup → restore drill. Proves a dump can be restored into a fresh database and that the restored copy is
complete and financially consistent. Run it before the pilot and monthly during it; keep the printed report.

    # against a throwaway source DB it builds itself (CI / laptop):
    uv run python -m scripts.restore_drill --build-source
    # against a real database (read-only on the source; restores into <db>_restore_<ts>):
    MONGODB_URI=... MONGODB_DB=harvest uv run python -m scripts.restore_drill

Needs `mongodump` and `mongorestore` (MongoDB Database Tools) on PATH, or MONGO_TOOLS_PREFIX, e.g.
"docker exec -i mongo" to run them inside a container. The restored database is dropped at the end unless
--keep is given. The drill FAILS (exit 1) if any collection count, index set or the ledger check differs.

Atlas note: on Atlas, prefer the built-in continuous backup with point-in-time restore (M10+), and run this
same comparison against a restored cluster; the script only needs the two connection strings.
"""
from __future__ import annotations

import argparse
import asyncio
import os
import shlex
import subprocess
import sys
import time

from pymongo import AsyncMongoClient

from app import db as dbmod
from app.services import ledger


def tool(cmd: list[str], stdin: bytes | None = None) -> bytes:
    prefix = shlex.split(os.environ.get("MONGO_TOOLS_PREFIX", ""))
    r = subprocess.run([*prefix, *cmd], input=stdin, capture_output=True, check=False)
    if r.returncode != 0:
        sys.stderr.write(r.stderr.decode()[-2000:])
        raise SystemExit(f"{cmd[0]} failed with exit code {r.returncode}")
    return r.stdout


async def snapshot(client: AsyncMongoClient, name: str) -> dict:
    database = client[name]
    out = {}
    for coll in sorted(await database.list_collection_names()):
        if coll.startswith("system."):
            continue
        idx = sorted(i["name"] for i in await (await database[coll].list_indexes()).to_list())
        out[coll] = {"count": await database[coll].count_documents({}), "indexes": idx}
    return out


async def ledger_check(uri: str, name: str) -> dict:
    await dbmod.connect(uri, name, create_indexes=False)
    try:
        return await ledger.reconcile(None)
    finally:
        await dbmod.disconnect()


async def build_source(uri: str, name: str) -> None:
    """A source DB with DEMO DATA plus some money movement, so the ledger part of the drill is meaningful."""
    from app.models import RescueCase
    from app.services import plans
    from app.services.settlement import settle_shipment, split_received
    from app.services.tx import run_in_transaction
    from scripts.seed import seed
    from scripts.setup_db import setup
    database = await dbmod.connect(uri, name, create_indexes=False)
    try:
        await setup(database)
        await seed()
        case = await RescueCase.find_one(RescueCase.caseNo == "HR-1041")
        _, ships = await plans.accept_plan(case, 1)
        for s in ships:
            acc = split_received(s.items, int(s.kg))
            await run_in_transaction(lambda sess, s=s, acc=acc: settle_shipment(s, acc, reason="restore drill", session=sess))
    finally:
        await dbmod.disconnect()


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--build-source", action="store_true", help="create a throwaway source DB with demo data first")
    ap.add_argument("--keep", action="store_true", help="keep the restored database")
    args = ap.parse_args()
    uri = os.environ.get("MONGODB_URI", "mongodb://localhost:27017/?directConnection=true")
    tools_uri = os.environ.get("MONGO_TOOLS_URI", uri)  # the URI as seen from where the tools run
    ts = time.strftime("%Y%m%d%H%M%S")
    src = f"drill_src_{ts}" if args.build_source else os.environ.get("MONGODB_DB", "harvest")
    dst = f"{src}_restore_{ts}"
    if args.build_source:
        await build_source(uri, src)

    t0 = time.monotonic()
    archive = tool(["mongodump", f"--uri={tools_uri}", f"--db={src}", "--archive", "--gzip", "--quiet"])
    t_dump = time.monotonic() - t0
    t0 = time.monotonic()
    tool(["mongorestore", f"--uri={tools_uri}", "--archive", "--gzip", f"--nsFrom={src}.*", f"--nsTo={dst}.*",
          "--quiet"], stdin=archive)
    t_restore = time.monotonic() - t0

    client = AsyncMongoClient(uri)
    a, b = await snapshot(client, src), await snapshot(client, dst)
    problems = [f"{c}: source {a.get(c)} vs restored {b.get(c)}" for c in sorted(set(a) | set(b)) if a.get(c) != b.get(c)]
    rec_src, rec_dst = await ledger_check(uri, src), await ledger_check(uri, dst)
    if not rec_dst.get("ok"):
        problems.append(f"restored ledger does not reconcile: {rec_dst}")
    keys = ("journals", "debitsPaise", "creditsPaise", "byAccountPaise")
    if {k: rec_src.get(k) for k in keys} != {k: rec_dst.get(k) for k in keys}:
        problems.append("ledger totals differ between source and restore")

    print(f"restore drill {ts}: {src} → {dst}")
    print(f"  dump {len(archive):,} bytes in {t_dump:.1f}s; restore in {t_restore:.1f}s")
    print(f"  {len(a)} collections, {sum(v['count'] for v in a.values()):,} documents compared, indexes compared")
    print(f"  ledger: {rec_dst.get('journals')} journals, debits {rec_dst.get('debitsPaise'):,} = credits {rec_dst.get('creditsPaise'):,} paise, ok={rec_dst.get('ok')}")
    if not args.keep:
        await client.drop_database(dst)
    if args.build_source:
        await client.drop_database(src)
    await client.close()
    if problems:
        print("FAILED:\n  " + "\n  ".join(problems))
        return 1
    print("PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
