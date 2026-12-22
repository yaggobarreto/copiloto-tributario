"""Carregamento do conjunto de regras ativo (tabela tax_rule_set) para o tax-engine.

O conjunto usado é o da versão configurada em RULE_SET_VERSION. Se ele não estiver no banco, usa
o seed empacotado no tax-engine com a mesma versão (desenvolvimento e testes). Conjuntos
publicados são imutáveis, por isso o motor é guardado em cache por versão.
"""

import json
import threading
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import TaxRuleRow, TaxRuleSet
from tax_engine import Engine, RuleSet, RuleSetError

SEEDS = ("example_2027",)
_cache: dict[str, Engine] = {}
_lock = threading.Lock()


def seed_rule_sets() -> dict[str, RuleSet]:
    sets = (RuleSet.from_seed(name) for name in SEEDS)
    return {rs.version: rs for rs in sets}


def rule_set_from_row(row: TaxRuleSet) -> RuleSet:
    return RuleSet.from_dict(
        {
            "rule_set": {
                "version": row.version,
                "description": row.description,
                "status": row.status,
                "source_notes": row.source_notes,
            },
            "rules": [
                {
                    "code": r.code,
                    "kind": r.kind,
                    "valid_from": r.valid_from,
                    "valid_to": r.valid_to,
                    "priority": r.priority,
                    "criteria": r.criteria,
                    "parameters": r.parameters,
                }
                for r in row.rules
            ],
        }
    )


def rule_set_to_rows(rule_set: RuleSet) -> list[dict[str, Any]]:
    rows = []
    for position, rule in enumerate(rule_set.rules):
        dumped = json.loads(rule.model_dump_json())
        rows.append(
            {
                "position": position,
                "code": rule.code,
                "kind": rule.kind,
                "valid_from": rule.valid_from,
                "valid_to": rule.valid_to,
                "priority": rule.priority,
                "criteria": {k: v for k, v in dumped["criteria"].items() if v},
                "parameters": {
                    k: (str(v).lower() if isinstance(v, bool) else str(v))
                    for k, v in rule.parameters.items()
                },
            }
        )
    return rows


def store_rule_set(db: Session, rule_set: RuleSet) -> TaxRuleSet:
    """Grava um conjunto (ex.: o seed) no banco. Usado pelo seed da demo e pelo admin."""
    row = TaxRuleSet(
        version=rule_set.version,
        description=rule_set.meta.description,
        status=rule_set.meta.status,
        source_notes=rule_set.meta.source_notes,
        published_at=datetime.now(UTC) if rule_set.is_published else None,
    )
    db.add(row)
    db.flush()
    for values in rule_set_to_rows(rule_set):
        db.add(TaxRuleRow(rule_set_id=row.id, **values))
    db.flush()
    return row


def load_rule_set(db: Session, version: str) -> RuleSet:
    row = db.scalars(select(TaxRuleSet).where(TaxRuleSet.version == version)).first()
    if row is not None:
        return rule_set_from_row(row)
    seeds = seed_rule_sets()
    if version in seeds:
        return seeds[version]
    raise RuleSetError(f"conjunto de regras {version} não encontrado")


def get_engine(db: Session, version: str | None = None) -> Engine:
    version = version or get_settings().rule_set_version
    with _lock:
        cached = _cache.get(version)
    if cached is not None:
        return cached
    engine = Engine(load_rule_set(db, version))
    with _lock:
        _cache[version] = engine
    return engine


def clear_cache() -> None:
    with _lock:
        _cache.clear()
