"""Garante que o pacote não usa float (SPEC §8.2: Decimal sempre)."""

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src" / "tax_engine"


def _float_usages(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id == "float":
            found.append(f"{path.name}:{node.lineno} uso de 'float'")
        elif isinstance(node, ast.Constant) and isinstance(node.value, float):
            found.append(f"{path.name}:{node.lineno} literal float {node.value!r}")
    return found


def test_no_float_in_engine() -> None:
    problems = [p for f in SRC.rglob("*.py") for p in _float_usages(f)]
    assert problems == [], "float proibido no tax-engine:\n" + "\n".join(problems)
