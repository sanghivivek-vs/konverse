"""Agent CRUD. The config is validated against the engine's AgentConfig schema so the
dashboard can only save configs the engine can actually run."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ValidationError

from ..models import Agent
from ..store import store

try:  # the engine package is a sibling; validate against its schema when available
    from konverse_engine.config import AgentConfig

    def _validate(cfg: dict[str, Any]) -> None:
        AgentConfig.model_validate(cfg)

except Exception:  # pragma: no cover - engine not installed in this env

    def _validate(cfg: dict[str, Any]) -> None:
        return None


router = APIRouter(prefix="/v1/agents", tags=["agents"])


class CreateAgent(BaseModel):
    tenant_id: str
    name: str
    config: dict[str, Any]


@router.post("")
def create_agent(body: CreateAgent) -> Agent:
    try:
        _validate(body.config)
    except ValidationError as exc:
        raise HTTPException(422, f"Invalid agent config: {exc.error_count()} error(s)") from exc
    agent = Agent(id=f"agent_{uuid.uuid4().hex[:12]}", tenant_id=body.tenant_id, name=body.name, config=body.config)
    return store.put_agent(agent)


@router.get("")
def list_agents(tenant_id: str) -> list[Agent]:
    return store.list_agents(tenant_id)


@router.get("/{agent_id}")
def get_agent(agent_id: str) -> Agent:
    agent = store.agents.get(agent_id)
    if not agent:
        raise HTTPException(404, "Agent not found")
    return agent
