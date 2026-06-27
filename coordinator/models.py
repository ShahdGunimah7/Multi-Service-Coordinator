"""Pydantic shapes for the coordinator.

Output shape matches the stretch-thu learner guide:
``{"results": {service_name: response, ...}, "partial": bool, "responded": [service_name, ...]}``.
"""
"""Pydantic shapes for the coordinator."""
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field


class AnswerRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=500)


class UpstreamResult(BaseModel):
    service: str
    status: Literal["ok", "error", "timeout"]
    latency_ms: float
    payload: Optional[dict] = None
    error: Optional[str] = None


class AnswerResponse(BaseModel):
    results: Dict[str, Optional[dict]]
    partial: bool
    responded: List[str]