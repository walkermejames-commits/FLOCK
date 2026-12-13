"""Trusted Stage 2 teaching fixture: zero incorrectly selects the default."""


def effective_timeout(timeout: int | None, default: int = 30) -> int:
    return timeout or default
