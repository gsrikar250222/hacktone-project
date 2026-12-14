"""E2E only: give the demo buyer 'Namma HoReCa Supply' an app login (+919811199999) so a test can cancel a load.
Refuses to run when ENV=production."""
import asyncio

from app.config import get_settings
from app.db import connect, disconnect
from app.models import Buyer, User


async def main() -> None:
    if get_settings().env == "production":
        raise SystemExit("refusing to run in production")
    await connect()
    b = await Buyer.find_one(Buyer.businessName == "Namma HoReCa Supply")
    if b is None:
        raise SystemExit("run scripts.seed first")
    u = await User.find_one(User.phone == "+919811199999") or await User(
        phone="+919811199999", name="Namma (e2e)", role="buyer", isDemo=True).insert()
    b.userId = u.id
    await b.save()
    print("linked", b.businessName, "to", u.phone)
    await disconnect()


if __name__ == "__main__":
    asyncio.run(main())
