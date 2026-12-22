"""Garante que o pacote não usa float (SPEC §8.2: Decimal sempre).

Proíbe literais float e chamadas `float(...)`. O nome `float` só pode aparecer em checagens
`isinstance(x, float)`, usadas justamente para recusar float na entrada.
"""

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src" / "tax_engine"


def _float_usages(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    allowed: set[int] = set()
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "isinstance"
            and len(node.args) == 2
        ):
            allowed.update(id(n) for n in ast.walk(node.args[1]))
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id == "float" and id(node) not in allowed:
            found.append(f"{path.name}:{node.lineno} uso de 'float'")
        elif isinstance(node, ast.Constant) and isinstance(node.value, float):
            found.append(f"{path.name}:{node.lineno} literal float {node.value!r}")
    return found


def test_no_float_in_engine() -> None:
    problems = [p for f in SRC.rglob("*.py") for p in _float_usages(f)]
    assert problems == [], "float proibido no tax-engine:\n" + "\n".join(problems)


def test_detector_catches_float(tmp_path: Path) -> None:
    sample = tmp_path / "x.py"
    sample.write_text("a = 0.5\nb = float('1')\nok = isinstance(a, float)\n", encoding="utf-8")
    assert len(_float_usages(sample)) == 2
