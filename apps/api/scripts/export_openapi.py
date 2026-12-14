"""Write the OpenAPI schema to packages/shared/openapi.json (no server or database needed)."""
import json
import sys
from pathlib import Path

from app.main import create_app

out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[3] / "packages" / "shared" / "openapi.json"
out.write_text(json.dumps(create_app(with_lifespan=False).openapi(), indent=1) + "\n")
print(f"wrote {out}")
