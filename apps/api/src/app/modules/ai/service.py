"""Explicação de simulação com IA (SPEC §13.2).

Fluxo: fatos (números já calculados) → cache → limite de custo → Claude → verificador de
números (1 nova tentativa) → texto padrão se algo falhar. Sem AI_API_KEY, sempre texto padrão.
"""

import hashlib
import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.logging import get_logger
from app.db.models import AiExplanation, AiUsage, Company, Simulation
from app.modules.ai import template
from app.modules.ai.facts import facts_for
from app.modules.ai.numbers import allowed_numbers, unknown_numbers
from app.modules.ai.prompts import explanation_v1 as prompt

log = get_logger("ai")
TEMPLATE_MODEL = "template"
MAX_OUTPUT_TOKENS = 1024
MAX_WORDS = 300  # 250 pedidas + folga para títulos


@dataclass(frozen=True)
class AiReply:
    text: str
    input_tokens: int
    output_tokens: int


class AiError(Exception):
    pass


Generator = Callable[[str, str, str], AiReply]
"""(model, system, user_message) -> resposta."""


def canonical_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def cache_key(kind: str, output: dict[str, Any], model: str) -> str:
    raw = kind + canonical_json(output) + prompt.PROMPT_VERSION + model
    return hashlib.sha256(raw.encode()).hexdigest()


def anthropic_generate(model: str, system: str, user: str) -> AiReply:  # pragma: no cover
    import anthropic

    client = _client()
    try:
        response = client.messages.create(
            model=model,
            max_tokens=MAX_OUTPUT_TOKENS,
            system=system,
            output_config={"effort": "low"},
            messages=[{"role": "user", "content": user}],
        )
    except anthropic.APIStatusError as exc:
        raise AiError(f"API de IA respondeu {exc.status_code}") from exc
    except anthropic.APIConnectionError as exc:
        raise AiError("falha de conexão com a API de IA") from exc
    if response.stop_reason == "refusal":
        raise AiError("a IA recusou a solicitação")
    text = "".join(b.text for b in response.content if b.type == "text").strip()
    if not text:
        raise AiError("resposta vazia da IA")
    return AiReply(text, response.usage.input_tokens, response.usage.output_tokens)


@lru_cache
def _client() -> Any:  # pragma: no cover
    import anthropic

    key = get_settings().ai_api_key
    return anthropic.Anthropic(
        api_key=key.get_secret_value() if key else None, timeout=30.0, max_retries=2
    )


_generator: Generator = anthropic_generate


def set_generator(fn: Generator) -> None:
    """Troca o gerador (testes)."""
    global _generator
    _generator = fn


def get_generator() -> Generator:
    return _generator


def _month() -> str:
    return datetime.now(UTC).strftime("%Y-%m")


def within_limits(db: Session, firm_id: uuid.UUID) -> bool:
    s = get_settings()
    month = _month()
    firm_used = db.scalar(
        select(func.coalesce(AiUsage.input_tokens + AiUsage.output_tokens, 0)).where(
            AiUsage.firm_id == firm_id, AiUsage.month == month
        )
    )
    total_used = db.scalar(
        select(func.coalesce(func.sum(AiUsage.input_tokens + AiUsage.output_tokens), 0)).where(
            AiUsage.month == month
        )
    )
    return (
        int(firm_used or 0) < s.ai_firm_monthly_token_limit
        and int(total_used or 0) < s.ai_monthly_token_limit
    )


def _add_usage(db: Session, firm_id: uuid.UUID, reply: AiReply) -> None:
    stmt = insert(AiUsage).values(
        firm_id=firm_id,
        month=_month(),
        input_tokens=reply.input_tokens,
        output_tokens=reply.output_tokens,
    )
    db.execute(
        stmt.on_conflict_do_update(
            index_elements=["firm_id", "month"],
            set_={
                "input_tokens": AiUsage.input_tokens + stmt.excluded.input_tokens,
                "output_tokens": AiUsage.output_tokens + stmt.excluded.output_tokens,
            },
        )
    )


def verify(text: str, facts_json: str) -> list[str]:
    """Problemas do texto: números fora dos fatos ou texto longo demais."""
    problems = [
        f"número fora do JSON: {n}" for n in unknown_numbers(text, allowed_numbers([facts_json]))
    ]
    if len(text.split()) > MAX_WORDS:
        problems.append("texto acima do limite de palavras")
    return problems


def _cached(db: Session, company_id: uuid.UUID, key: str) -> AiExplanation | None:
    return db.scalars(
        select(AiExplanation).where(
            AiExplanation.company_id == company_id, AiExplanation.cache_key == key
        )
    ).first()


def _save(
    db: Session,
    company_id: uuid.UUID,
    key: str,
    model: str,
    content: str,
    source: str,
    reply: AiReply | None = None,
) -> AiExplanation:
    row = AiExplanation(
        company_id=company_id,
        cache_key=key,
        model=model,
        prompt_version=prompt.PROMPT_VERSION,
        content=content,
        source=source,
        input_tokens=reply.input_tokens if reply else None,
        output_tokens=reply.output_tokens if reply else None,
    )
    db.add(row)
    db.flush()
    return row


def explain(db: Session, sim: Simulation, company: Company) -> tuple[AiExplanation, bool]:
    """Devolve (explicação, veio_do_cache)."""
    settings = get_settings()
    facts = facts_for(sim, company)
    facts_json = json.dumps(facts, ensure_ascii=False, indent=1)
    use_ai = settings.ai_enabled and within_limits(db, company.firm_id)
    model = settings.ai_model if use_ai else TEMPLATE_MODEL
    key = cache_key(sim.kind, sim.output, model)
    cached = _cached(db, company.id, key)
    if cached is not None:
        return cached, True

    if use_ai:
        user = prompt.user_message(facts_json)
        total = AiReply("", 0, 0)
        for attempt in range(2):
            try:
                reply = _generator(model, prompt.SYSTEM_PROMPT, user)
            except AiError as exc:
                log.warning("ai.generation_failed", error=str(exc))
                break
            total = AiReply(
                reply.text,
                total.input_tokens + reply.input_tokens,
                total.output_tokens + reply.output_tokens,
            )
            problems = verify(reply.text, facts_json)
            if not problems:
                _add_usage(db, company.firm_id, total)
                return _save(db, company.id, key, model, reply.text, "ai", total), False
            log.info("ai.verification_failed", attempt=attempt + 1, problems=problems[:5])
            user = f"{prompt.user_message(facts_json)}\n\n{prompt.RETRY_NOTE}"
        if total.input_tokens:
            _add_usage(db, company.firm_id, total)
        # IA falhou: texto padrão, sem guardar no cache da IA (nova tentativa futura é possível).
        text = template.render(facts)
        return AiExplanation(
            id=uuid.uuid4(),
            company_id=company.id,
            cache_key=key,
            model=TEMPLATE_MODEL,
            prompt_version=prompt.PROMPT_VERSION,
            content=text,
            source="template",
            created_at=datetime.now(UTC),
        ), False

    template_key = cache_key(sim.kind, sim.output, TEMPLATE_MODEL)
    return _save(
        db, company.id, template_key, TEMPLATE_MODEL, template.render(facts), "template"
    ), False
