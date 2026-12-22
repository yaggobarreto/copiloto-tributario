"""Worker arq: `uv run arq app.workers.main.WorkerSettings`.

As tarefas são funções síncronas registradas com `@task`; o worker as executa em threads.
"""

import asyncio
from collections.abc import Callable, Coroutine
from typing import Any, ClassVar

from arq.connections import RedisSettings

from app.config import get_settings
from app.core.logging import configure_logging
from app.workers.queue import TASKS, _load_tasks

_load_tasks()
configure_logging(get_settings().log_json)


def _init_sentry() -> None:
    settings = get_settings()
    if settings.sentry_dsn:
        import sentry_sdk

        sentry_sdk.init(
            dsn=settings.sentry_dsn, environment=settings.app_env, traces_sample_rate=0.0
        )


_init_sentry()


def _wrap(name: str, fn: Callable[..., Any]) -> Callable[..., Coroutine[Any, Any, Any]]:
    async def run(_ctx: dict[str, Any], **kwargs: Any) -> Any:
        return await asyncio.to_thread(fn, **kwargs)

    run.__name__ = name
    run.__qualname__ = name
    return run


class WorkerSettings:
    functions: ClassVar[list[Any]] = [_wrap(name, fn) for name, fn in TASKS.items()]
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    max_jobs = 4
    job_timeout = 60 * 30
