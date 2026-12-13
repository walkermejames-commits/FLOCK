"""Trusted Stage 2 expected result; None means default while zero stays zero."""


def effective_timeout(timeout: int | None, default: int = 30) -> int:
    return default if timeout is None else timeout
