from functools import lru_cache

from ..config import get_settings
from .base import Provider


@lru_cache
def get_provider() -> Provider:
    if get_settings().is_rules:
        from .baseline import BaselineProvider

        return BaselineProvider()
    from .hosted import HostedProvider

    return HostedProvider()
