"""
Retry logic con backoff exponencial usando tenacity.

Provee decoradores reutilizables para reintentar operaciones
que pueden fallar de forma transitoria (timeouts, errores de red, etc).
"""

from tenacity import (
    retry,
    stop_after_attempt,
    wait_exponential,
    retry_if_exception_type,
    before_sleep_log,
)
import logging

from config.settings import MAX_RETRIES, RETRY_BACKOFF_BASE, RETRY_BACKOFF_MAX

logger = logging.getLogger("retry")


def scraping_retry(func=None, *, max_attempts=None, backoff_base=None, backoff_max=None):
    """
    Decorador de retry para operaciones de scraping.

    Reintenta en excepciones transitorias con backoff exponencial.
    Configurable via parametros o settings globales.

    Uso:
        @scraping_retry
        async def fetch_data():
            ...

        @scraping_retry(max_attempts=5)
        async def fetch_data():
            ...
    """
    attempts = max_attempts or MAX_RETRIES
    base = backoff_base or RETRY_BACKOFF_BASE
    max_wait = backoff_max or RETRY_BACKOFF_MAX

    decorator = retry(
        stop=stop_after_attempt(attempts),
        wait=wait_exponential(multiplier=base, max=max_wait),
        retry=retry_if_exception_type((
            TimeoutError,
            ConnectionError,
            OSError,
        )),
        before_sleep=before_sleep_log(logger, logging.WARNING),
        reraise=True,
    )

    if func is not None:
        return decorator(func)
    return decorator
