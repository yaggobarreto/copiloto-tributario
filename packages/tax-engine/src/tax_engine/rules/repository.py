"""Interface de carregamento de conjuntos de regras.

O motor não sabe de onde as regras vêm. A API implementa um repositório sobre o banco
(`tax_rule_set` / `tax_rule`); testes e ferramentas usam memória ou YAML.
"""

from collections.abc import Iterable
from pathlib import Path
from typing import Protocol

from tax_engine.errors import RuleSetError
from tax_engine.rules.schema import RuleSet


class RuleRepository(Protocol):
    def get(self, version: str) -> RuleSet: ...

    def versions(self) -> list[str]: ...


class InMemoryRuleRepository:
    def __init__(self, rule_sets: Iterable[RuleSet] = ()) -> None:
        self._sets: dict[str, RuleSet] = {}
        for rule_set in rule_sets:
            self.add(rule_set)

    def add(self, rule_set: RuleSet) -> None:
        if rule_set.version in self._sets:
            raise RuleSetError(f"versão já existente: {rule_set.version}")
        self._sets[rule_set.version] = rule_set

    def get(self, version: str) -> RuleSet:
        try:
            return self._sets[version]
        except KeyError:
            raise RuleSetError(f"conjunto de regras não encontrado: {version}") from None

    def versions(self) -> list[str]:
        return sorted(self._sets)


class YamlDirectoryRuleRepository(InMemoryRuleRepository):
    """Carrega todos os `*.yaml` de uma pasta."""

    def __init__(self, folder: str | Path) -> None:
        super().__init__(RuleSet.from_yaml(p) for p in sorted(Path(folder).glob("*.yaml")))
