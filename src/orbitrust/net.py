"""
HTTP requests with a timeout and retries with growing pauses.
"""

import time

import httpx

from orbitrust import config

RETRY_STATUS = [429, 500, 502, 503, 504]


def request(client, method, url, **kwargs):
    """Send a request; retry on network errors and busy servers."""
    for attempt in range(config.REQUEST_RETRIES + 1):
        last = attempt == config.REQUEST_RETRIES
        try:
            reply = client.request(method, url, timeout=config.REQUEST_TIMEOUT_S, **kwargs)
        except httpx.TransportError:
            if last:
                raise
        else:
            if reply.status_code not in RETRY_STATUS or last:
                if reply.is_error:
                    raise RuntimeError(f"{method} {url}: {reply.status_code} {reply.text[:300]}")
                return reply

        time.sleep(2 * 2**attempt)
