"""Multi-service coordinator — Stretch Thu (Honors Track).

The coordinator exposes a single POST /answer endpoint. On each call it:
1. Calls the classifier service to identify which downstream service(s)
   should answer the question.
2. Fans out to the selected service(s) via httpx.AsyncClient with a
   per-call 5-second timeout.
3. Aggregates the responses and returns a single AnswerResponse.
4. If any upstream returns a 5xx or times out, the coordinator returns
   200 with `partial: true` and a per-service attribution payload —
   never a 5xx that would lose the working upstream's response.
"""
"""Multi-service coordinator — Stretch Thu Honors Track."""
import asyncio
import logging
import time
from typing import Dict, List

import httpx
from fastapi import FastAPI, HTTPException

try:
    from .models import AnswerRequest, AnswerResponse
    from .upstream import call_upstream
except ImportError:
    from models import AnswerRequest, AnswerResponse
    from upstream import call_upstream


logger = logging.getLogger(__name__)

app = FastAPI(title="Stretch Thu — Multi-Service Coordinator")


CLASSIFIER_URL = "http://classifier_svc:8000/classify"

SERVICE_URLS: Dict[str, str] = {
    "nlp_svc": "http://nlp_svc:8000/extract",
    "kg_svc": "http://kg_svc:8000/kg/query",
    "rag_svc": "http://rag_svc:8000/rag/answer",
}

SERVICE_TIMEOUTS: Dict[str, float] = {
    "nlp_svc": 5.0,
    "kg_svc": 5.0,
    "rag_svc": 10.0,
}


async def classify_question(question: str) -> List[str]:
    """Call classifier service and return selected service names."""
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(5.0)) as client:
            response = await client.post(CLASSIFIER_URL, json={"question": question})

        response.raise_for_status()
        data = response.json()
        routes = data.get("routes", [])

        selected = [
            route["service"]
            for route in routes
            if route.get("service") in SERVICE_URLS
        ]

        return selected or ["rag_svc"]

    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail={
                "error": "classifier_unavailable",
                "message": str(exc),
            },
        )


def normalize_upstream_result(item):
    """Accept either dict or Pydantic model from call_upstream."""
    if hasattr(item, "model_dump"):
        return item.model_dump()
    return item


@app.post("/answer", response_model=AnswerResponse)
async def answer(req: AnswerRequest):
    """Classify → fan out → aggregate → respond."""
    start_ms = time.perf_counter() * 1000

    selected_services = await classify_question(req.question)

    tasks = [
        call_upstream(
            service=service,
            url=SERVICE_URLS[service],
            payload={"question": req.question},
            timeout_s=SERVICE_TIMEOUTS.get(service, 5.0),
        )
        for service in selected_services
    ]

    upstream_results = [
        normalize_upstream_result(item)
        for item in await asyncio.gather(*tasks)
    ]

    responded = [
        item["service"]
        for item in upstream_results
        if item.get("status") == "ok"
    ]

    failed = [
        item["service"]
        for item in upstream_results
        if item.get("status") != "ok"
    ]

    if not responded:
        raise HTTPException(
            status_code=503,
            detail={
                "error": "all_upstreams_failed",
                "called": selected_services,
                "failed": failed,
                "upstreams": upstream_results,
            },
        )

    results = {}

    for item in upstream_results:
        service = item["service"]

        if item.get("status") == "ok":
            if "payload" in item:
                results[service] = item.get("payload")
            elif "result" in item:
                results[service] = item.get("result")
            else:
                results[service] = item
        else:
            results[service] = None

    partial = bool(failed and responded)
    total_latency_ms = round((time.perf_counter() * 1000) - start_ms, 2)

    logger.info(
        "coordinator_request called=%s responded=%s failed=%s partial=%s latency_ms=%s",
        selected_services,
        responded,
        failed,
        partial,
        total_latency_ms,
    )

    return AnswerResponse(
        results=results,
        partial=partial,
        responded=responded,
    )


@app.get("/healthz")
async def healthz():
    return {"status": "ok", "service": "coordinator"}