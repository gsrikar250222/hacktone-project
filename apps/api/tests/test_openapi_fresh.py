import json
from pathlib import Path

from app.main import create_app

SHARED = Path(__file__).resolve().parents[3] / "packages" / "shared" / "openapi.json"


def test_shared_types_are_generated_from_current_api():
    """Fails when the API changed without `npm run gen -w @harvest/shared`."""
    assert json.loads(SHARED.read_text()) == json.loads(json.dumps(create_app(with_lifespan=False).openapi()))
