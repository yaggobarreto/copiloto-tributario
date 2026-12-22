"""Interfaces das ferramentas do agente conversacional (SPEC §13.4, fase 3).

Só as definições: nomes, descrições e esquemas de entrada no formato de tools da API do Claude.
Quando o agente for implementado, cada ferramenta roda com a sessão (e o RLS) do usuário que
está conversando, e cálculos passam sempre pelo tax-engine.
"""

from typing import Any

TOOLS: list[dict[str, Any]] = [
    {
        "name": "get_company_summary",
        "description": "Resumo da empresa: regime, faturamento do período, carga e pendências.",
        "input_schema": {
            "type": "object",
            "properties": {"company_id": {"type": "string", "format": "uuid"}},
            "required": ["company_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "run_pricing_simulation",
        "description": "Simula preço para uma margem desejada usando o motor de regras.",
        "input_schema": {
            "type": "object",
            "properties": {
                "company_id": {"type": "string", "format": "uuid"},
                "product_ref": {"type": "string"},
                "cost": {"type": "string", "description": "custo unitário em reais, decimal"},
                "target_margin": {"type": "string", "description": "fração, ex.: 0.20"},
            },
            "required": ["company_id", "product_ref", "cost", "target_margin"],
            "additionalProperties": False,
        },
    },
    {
        "name": "list_open_issues",
        "description": "Inconsistências abertas nas notas da empresa.",
        "input_schema": {
            "type": "object",
            "properties": {
                "company_id": {"type": "string", "format": "uuid"},
                "severity": {"type": "string", "enum": ["info", "warning", "error"]},
            },
            "required": ["company_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "explain_rule",
        "description": "Explica uma regra do conjunto ativo pelo código (ex.: CBS_STANDARD_RATE).",
        "input_schema": {
            "type": "object",
            "properties": {"rule_code": {"type": "string"}},
            "required": ["rule_code"],
            "additionalProperties": False,
        },
    },
    {
        "name": "create_task_for_accountant",
        "description": "Registra uma pergunta do empresário para o contador responder.",
        "input_schema": {
            "type": "object",
            "properties": {
                "company_id": {"type": "string", "format": "uuid"},
                "question": {"type": "string", "maxLength": 1000},
            },
            "required": ["company_id", "question"],
            "additionalProperties": False,
        },
    },
]
