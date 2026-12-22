"""Auxiliares compartilhados pelos testes (no pythonpath do pytest)."""

from decimal import Decimal

from tax_engine import RuleSet


def rule_set_with_rates(
    cbs: Decimal, ibs_state: Decimal = Decimal(0), ibs_city: Decimal = Decimal(0)
) -> RuleSet:
    def rate(code: str, value: Decimal) -> dict[str, object]:
        return {
            "code": code,
            "kind": "rate",
            "valid_from": "2027-01-01",
            "parameters": {"rate": str(value)},
        }

    return RuleSet.from_dict(
        {
            "rule_set": {"version": f"prop-{cbs}", "description": "teste", "status": "published"},
            "rules": [
                rate("CBS_STANDARD_RATE", cbs),
                rate("IBS_STATE_RATE", ibs_state),
                rate("IBS_CITY_RATE", ibs_city),
            ],
        }
    )
