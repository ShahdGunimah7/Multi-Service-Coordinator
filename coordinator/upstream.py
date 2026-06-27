"""httpx.AsyncClient helpers — per-call timeout enforcement.

Catches a common mistake where learners set the timeout at the session
level (once across the whole AsyncClient lifecycle) instead of per
.get/.post call. The session-level timeout still applies but does not
fire per call, so slow upstreams can starve faster ones.
"""
"""httpx.AsyncClient helpers — per-call timeout enforcement."""
import logging
import time

import httpx

logger = logging.getLogger(__name__)


async def call_upstream(service: str, url: str, payload: dict, timeout_s: float = 5.0):
    """Call one upstream service and return an UpstreamResult-shaped dict."""
    start_ms = time.perf_counter() * 1000

    def latency_ms() -> float:
        return round((time.perf_counter() * 1000) - start_ms, 2)

    def log_and_return(result: dict) -> dict:
        logger.info(
            "upstream_call service=%s status=%s latency_ms=%s",
            result.get("service"),
            result.get("status"),
            result.get("latency_ms"),
        )
        return result

    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(timeout_s)) as client:
            response = await client.post(url, json=payload)

        status_code = getattr(response, "status_code", 200)

        if status_code >= 500:
            return log_and_return(
                {
                    "service": service,
                    "status": "error",
                    "latency_ms": latency_ms(),
                    "payload": None,
                    "error": f"upstream returned HTTP {status_code}",
                }
            )

        if status_code >= 400:
            return log_and_return(
                {
                    "service": service,
                    "status": "error",
                    "latency_ms": latency_ms(),
                    "payload": None,
                    "error": f"upstream returned HTTP {status_code}",
                }
            )

        return log_and_return(
            {
                "service": service,
                "status": "ok",
                "latency_ms": latency_ms(),
                "payload": response.json(),
                "error": None,
            }
        )

    except httpx.TimeoutException:
        return log_and_return(
            {
                "service": service,
                "status": "timeout",
                "latency_ms": latency_ms(),
                "payload": None,
                "error": "upstream request timed out",
            }
        )

    except Exception as exc:
        return log_and_return(
            {
                "service": service,
                "status": "error",
                "latency_ms": latency_ms(),
                "payload": None,
                "error": str(exc),
            }
        )