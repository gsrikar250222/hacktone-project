"""FPO operations read models: the load board and payments due, scoped to the caller's FPO."""
import pytest
from beanie import PydanticObjectId

from app.models import Buyer, Fpo, GeoPoint, User

from .conftest import needs_mongo
from .helpers import Api, staff_login

pytestmark = needs_mongo


@pytest.fixture
def api():
    return Api()


async def _buyer(api, c, buyer_id, phone):
    await api.login(c, phone)
    u = await User.find_one(User.phone == phone)
    u.role = "buyer"
    await u.save()
    b = await Buyer.get(buyer_id)
    b.userId = u.id
    await b.save()


async def test_load_board_shows_the_next_step_for_each_load_and_only_our_fpo(db, api):
    async with api.client() as farmer, api.client() as staff, api.client() as buyer, api.client() as other:
        fpo = (await farmer.get("/api/v1/fpos")).json()[0]
        await api.farmer(farmer, "+919855500001", fpo["id"])
        case = (await farmer.post("/api/v1/cases", json={"confirmed": True, "crop": "Tomato", "qtyKg": 1000, "reason": "buyer_cancelled",
                                                         "hoursLeft": 36, "grade": {"A": 50, "B": 30, "C": 20}})).json()
        await farmer.post(f"/api/v1/cases/{case['id']}/plan")
        await farmer.post(f"/api/v1/cases/{case['id']}/plans/1/accept")
        await staff_login(api, staff, "+919855500002", PydanticObjectId(fpo["id"]), role="fpo_staff")
        board = (await staff.get(f"/api/v1/fpo/shipments?caseId={case['id']}")).json()
        assert board and {r["stage"] for r in board} == {"await_confirmation"}
        first = max(board, key=lambda r: r["kg"])
        assert first["caseNo"] == case["caseNo"] and sum(first["plannedKg"].values()) == first["kg"]
        assert first["plannedTransportPaise"] > 0 and first["confirmBy"]
        await _buyer(api, buyer, PydanticObjectId(first["buyerId"]), "+919855500003")
        assert (await buyer.post(f"/api/v1/loads/{first['id']}/confirm")).status_code == 200
        row = next(r for r in (await staff.get("/api/v1/fpo/shipments")).json() if r["id"] == first["id"])
        assert row["stage"] == "book_truck" and row["buyerPhone"] == "+919855500003"
        await staff.post(f"/api/v1/fpo/shipments/{first['id']}/book", json={"vehicleNo": "AP03TX9999", "driverPhone": "+919800000009"})
        row = next(r for r in (await staff.get("/api/v1/fpo/shipments")).json() if r["id"] == first["id"])
        assert row["stage"] == "weigh_pickup"
        await staff.post(f"/api/v1/shipments/{first['id']}/status", json={"status": "picked_up", "weighedKg": row["plannedKg"]})
        await buyer.post(f"/api/v1/shipments/{first['id']}/deliver", json={"receivedKg": row["kg"]})
        row = next(r for r in (await staff.get("/api/v1/fpo/shipments")).json() if r["id"] == first["id"])
        assert row["stage"] == "await_acknowledgement" and row["disputeWindowEndsAt"]
        assert (await staff.post(f"/api/v1/shipments/{first['id']}/acknowledge")).status_code == 200
        assert first["id"] not in {r["id"] for r in (await staff.get("/api/v1/fpo/shipments")).json()}  # done → off the board
        pays = (await staff.get("/api/v1/fpo/payments")).json()
        assert len(pays) == 1 and pays[0]["status"] == "pending" and pays[0]["caseNo"] == case["caseNo"]
        assert pays[0]["overdue"] is False and pays[0]["amountPaise"] > 0
        # another FPO's staff sees nothing
        other_fpo = await Fpo(name="Other FPO (test)", district="Chittoor", location=GeoPoint.of(13.2, 79.1)).insert()
        await staff_login(api, other, "+919855500004", other_fpo.id, role="fpo_staff")
        assert (await other.get("/api/v1/fpo/shipments?state=all")).json() == []
        assert (await other.get("/api/v1/fpo/payments?status=all")).json() == []
        # buyers and farmers cannot read the board
        assert (await buyer.get("/api/v1/fpo/shipments")).status_code == 403
        assert (await farmer.get("/api/v1/fpo/payments")).status_code == 403


async def test_case_list_shows_triage_state(db, api):
    async with api.client() as staff:
        fpo = await Fpo.find_one({"isDemo": True})
        await staff_login(api, staff, "+919855500010", fpo.id, role="fpo_staff")
        items = (await staff.get("/api/v1/fpo/cases")).json()["items"]
        assert items and all("triagedAt" in c and "needsFpoAttention" in c for c in items)
