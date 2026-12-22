"""Exporta o OpenAPI da API para apps/web/openapi.json (base do cliente TypeScript)."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api" / "src"))

from app.main import create_app  # noqa: E402

target = ROOT / "apps" / "web" / "openapi.json"
target.write_text(
    json.dumps(create_app().openapi(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
)
print(f"OpenAPI exportado para {target.relative_to(ROOT)}")
