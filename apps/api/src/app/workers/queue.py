"""Fila de tarefas (Redis + arq). Com TASKS_INLINE=true, executa no próprio processo.

Cada tarefa recebe explicitamente o escopo de tenant (firm_id/company_id) já autorizado pela
API, e o worker abre a sessão de banco com esse escopo (RLS continua ativo no worker).
"""

import asyncio
import importlib
from collections.abc import Callable
from typing import Any

from app.config import get_settings

TASKS: dict[str, Callable[..., Any]] = {}
TASK_MODULES = (
    "app.modules.ingestion.service",
    "app.modules.simulation.service",
    "app.modules.reports.service",
)


def task(name: str) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    def register(fn: Callable[..., Any]) -> Callable[..., Any]:
        TASKS[name] = fn
        return fn

    return register


def enqueue(name: str, **kwargs: Any) -> None:
    _load_tasks()
    if name not in TASKS:
        raise KeyError(f"tarefa desconhecida: {name}")
    if get_settings().tasks_inline:
        TASKS[name](**kwargs)
        return
    asyncio.run(_enqueue_arq(name, kwargs))


async def _enqueue_arq(name: str, kwargs: dict[str, Any]) -> None:
    from arq import create_pool
    from arq.connections import RedisSettings

    pool = await create_pool(RedisSettings.from_dsn(get_settings().redis_url))
    try:
        await pool.enqueue_job(name, **kwargs)
    finally:
        await pool.aclose()


def _load_tasks() -> None:
    """Importa os módulos que registram tarefas (evita import circular)."""
    for module in TASK_MODULES:
        importlib.import_module(module)
