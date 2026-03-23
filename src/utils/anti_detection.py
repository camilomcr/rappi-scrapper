"""Estrategias anti-deteccion para el scraper."""

import random

from fake_useragent import UserAgent
from config.settings import VIEWPORT, VIEWPORT_VARIANCE, RANDOMIZE_VIEWPORT

_ua = UserAgent(browsers=["chrome", "edge"], os=["windows", "macos"])


def get_random_user_agent() -> str:
    """Retorna un User-Agent aleatorio de Chrome/Edge en desktop."""
    return _ua.random


def get_randomized_viewport() -> dict:
    """Retorna un viewport con variacion aleatoria para evitar fingerprinting."""
    if not RANDOMIZE_VIEWPORT:
        return VIEWPORT

    return {
        "width": VIEWPORT["width"] + random.randint(-VIEWPORT_VARIANCE, VIEWPORT_VARIANCE),
        "height": VIEWPORT["height"] + random.randint(-VIEWPORT_VARIANCE, VIEWPORT_VARIANCE),
    }


def get_random_delay(min_delay: float, max_delay: float) -> float:
    """Retorna un delay aleatorio entre min y max."""
    return random.uniform(min_delay, max_delay)
