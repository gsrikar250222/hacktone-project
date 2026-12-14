"""MongoDB multi-document transactions.

Every money- or capacity-changing operation runs inside one transaction, so a crash or a concurrent
request can never leave half of it applied (for example an accepted plan with only some capacity held).
Transactions need a replica set: MongoDB Atlas always is one, and local dev/CI run `mongod --replSet rs0`.

`with_transaction` retries the callback on TransientTransactionError (write conflicts between two
concurrent requests), so callbacks must be safe to run more than once: read state inside the callback and
write with conditional filters (`{"_id": x, "status": "from"}`).
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable

from pymongo import ReadPreference, WriteConcern
from pymongo.read_concern import ReadConcern

from .. import db as dbmod


class TxAbort(Exception):  # noqa: N818
    """Raise inside a transaction callback to roll everything back and re-raise `error` to the caller."""

    def __init__(self, error: Exception):
        super().__init__(str(error))
        self.error = error


async def run_in_transaction[T](fn: Callable[..., Awaitable[T]]) -> T:
    """Run `fn(session)` in a transaction with majority read/write concern. Domain errors raised inside
    roll the transaction back and propagate unchanged."""
    async with dbmod.client().start_session() as session:
        try:
            return await session.with_transaction(
                fn, read_concern=ReadConcern("snapshot"), write_concern=WriteConcern("majority"),
                read_preference=ReadPreference.PRIMARY)
        except TxAbort as e:
            raise e.error from None
