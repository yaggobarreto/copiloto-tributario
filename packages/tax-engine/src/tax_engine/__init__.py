"""Motor de regras tributárias determinístico (CBS/IBS).

Regras são dados versionados com vigência; o motor não tem I/O de rede nem banco.
"""

from tax_engine.engine import Engine
from tax_engine.errors import InvalidInputError, MissingRuleError, RuleSetError, TaxEngineError
from tax_engine.models import (
    CompanyProfile,
    EngineResult,
    Factor,
    ItemTaxResult,
    OperationItem,
    Period,
    PricingInput,
    PricingResult,
    RegimeComparison,
    ScenarioResult,
    TaxContext,
)
from tax_engine.rules.repository import (
    InMemoryRuleRepository,
    RuleRepository,
    YamlDirectoryRuleRepository,
)
from tax_engine.rules.schema import AppliedRule, RuleContext, RuleCriteria, RuleSet, TaxRule
from tax_engine.version import ENGINE_VERSION

__version__ = ENGINE_VERSION

__all__ = [
    "ENGINE_VERSION",
    "AppliedRule",
    "CompanyProfile",
    "Engine",
    "EngineResult",
    "Factor",
    "InMemoryRuleRepository",
    "InvalidInputError",
    "ItemTaxResult",
    "MissingRuleError",
    "OperationItem",
    "Period",
    "PricingInput",
    "PricingResult",
    "RegimeComparison",
    "RuleContext",
    "RuleCriteria",
    "RuleRepository",
    "RuleSet",
    "RuleSetError",
    "ScenarioResult",
    "TaxContext",
    "TaxEngineError",
    "TaxRule",
    "YamlDirectoryRuleRepository",
    "__version__",
]
