"""Map explorer: nearby lots, farmers, buyers, trucks and ranked matches, with per-role privacy."""
import pytest
from beanie import PydanticObjectId

from app.models import Buyer, Farmer, User
from app.routers.map import _gross_per_kg, km_between

from .conftest import needs_mongo
from .helpers import DEMO_FPO_LOC, Api, staff_login

pytestmark = needs_mongo


@pytest.fixture
def api():
    return Api()


def test_gross_per_kg_only_counts_priced_grades():
    gross, covered = _gross_per_kg({"A": 50, "B": 30, "C": 20}, {"A": 10, "B": 5, "C": None})
    assert covered == pytest.approx(0.8) and gross == pytest.approx((5 + 1.5) / 0.8)
    assert _gross_per_kg({"A": 100, "B": 0, "C": 0}, {"A": None, "B": 4, "C": None}) == (0.0, 0.0)
    assert km_between((13.55, 78.50), (13.55, 78.50)) == 0


async def test_map_ranks_matches_and_hides_what_each_role_should_not_see(db, api):
    async with api.client() as farmer, api.client() as staff, api.client() as buyer:
        fpo = (await farmer.get("/api/v1/fpos")).json()[0]
        await api.farmer(farmer, "+919833300001", fpo["id"])
        case = (await farmer.post("/api/v1/cases", json={"confirmed": True, "crop": "Tomato", "qtyKg": 1200, "reason": "price_crash",
                                                         "hoursLeft": 30, "grade": {"A": 50, "B": 30, "C": 20}})).json()
        url = f"/api/v1/map/nearby?lat={DEMO_FPO_LOC['lat']}&lng={DEMO_FPO_LOC['lng']}&radiusKm=300&crop=Tomato"

        r = await farmer.get(url)
        assert r.status_code == 200, r.text
        m = r.json()
        lot = next(x for x in m["lots"] if x["id"] == case["id"])
        assert lot["approximate"] is False and "farmerName" not in lot and "phone" not in str(m)
        assert m["farmerCount"] >= 1 and m["villages"] == []  # farmers see counts, not people
        assert m["buyers"], "seeded buyers with open offers should show"
        mine = [x for x in m["matches"] if x["lotId"] == case["id"]]
        assert mine, "the lot should match at least one verified buyer"
        nets = [x["estNet"] for x in m["matches"]]
        assert nets == sorted(nets, reverse=True) and all(n > 0 for n in nets)
        assert [x["rank"] for x in m["matches"]] == list(range(1, len(m["matches"]) + 1))
        assert all(x["estNetPerKg"] > 0 and "km" in x["why"] for x in mine)

        urgent = (await farmer.get(url + "&sort=urgency")).json()["matches"]
        hrs = [x["hoursLeft"] for x in urgent]
        assert hrs == sorted(hrs)

        await staff_login(api, staff, "+919833300002", PydanticObjectId(fpo["id"]), role="fpo_staff")
        s = (await staff.get(url)).json()
        assert any(v["village"] == "Madanapalle" and v["farmers"] >= 1 for v in s["villages"])
        assert next(x for x in s["lots"] if x["id"] == case["id"])["approximate"] is False

        # a buyer: lot pins rounded, no competitor list, only matches on its own offers
        top = mine[0]
        await api.login(buyer, "+919833300003")
        u = await User.find_one(User.phone == "+919833300003")
        u.role = "buyer"
        await u.save()
        b = await Buyer.get(PydanticObjectId(top["buyerId"]))
        b.userId = u.id
        await b.save()
        bm = (await buyer.get(url)).json()
        bl = next(x for x in bm["lots"] if x["id"] == case["id"])
        assert bl["approximate"] is True and bl["lat"] == round(bl["lat"], 2)
        assert bm["buyers"] == [] and bm["buyerCount"] >= 1
        assert bm["matches"] and {x["buyerId"] for x in bm["matches"]} == {top["buyerId"]}


async def test_map_radius_and_validation(db, api):
    async with api.client() as farmer:
        fpo = (await farmer.get("/api/v1/fpos")).json()[0]
        await api.farmer(farmer, "+919833300011", fpo["id"])
        far = (await farmer.get("/api/v1/map/nearby?lat=28.61&lng=77.21&radiusKm=20")).json()  # Delhi
        assert far["lots"] == [] and far["matches"] == []
        assert (await farmer.get("/api/v1/map/nearby?lat=13.5&lng=78.5&radiusKm=500")).status_code == 422
        assert (await farmer.get("/api/v1/map/nearby?lat=95&lng=78.5")).status_code == 422
        assert await Farmer.find_one(Farmer.village == "Madanapalle") is not None
