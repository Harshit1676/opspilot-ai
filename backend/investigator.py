"""Bounded single-worker investigation. SQLite commits separate graph decisions."""

import asyncio
from copy import deepcopy
from datetime import UTC, datetime
from typing import Callable, TypedDict
from uuid import UUID

from langchain_core.runnables import RunnableConfig, RunnableLambda
from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context

from diagnostics.contracts import EVENTS, MAX_EVENTS, TOOL
from .errors import ApiError
from .mcp_client import DiagnosticClient, valid_arguments
from .observations import Observation, ProbeResult
from .repository import IncidentRepository
from .runs import Conclusion, Evidence, Run
from . import decision_store
from .decisions import AdapterFailure, DecisionAdapter, Measurements, project

MODEL_SECONDS = 30
LOCAL_RUN_SECONDS = 75


class Choice(TypedDict):
    tool: str
    arguments: dict


class State(TypedDict, total=False):
    incident_id: UUID
    run_id: UUID
    service_id: str
    allowed: tuple[str, ...]
    evidence: list[Evidence]
    steps: int
    deadline: float
    choice: Choice | None
    reason: str
    conclusion: Conclusion
    local: bool
    symptom: str
    decisions: int


def choose(state: State) -> Choice | None:
    if not state["evidence"]:
        return {"tool": TOOL, "arguments": {"service_id": state["service_id"]}}
    first = state["evidence"][0].result
    if (
        EVENTS in state["allowed"]
        and state["steps"] == 1
        and first.health
        and first.health.status == "unhealthy"
    ):
        return {
            "tool": EVENTS,
            "arguments": {"service_id": state["service_id"], "limit": MAX_EVENTS},
        }
    return None


def conclude(items: list[Evidence], reason: str = "") -> Conclusion:
    ids = [item.evidence_id for item in items]
    health = items[0].result.health if items else None
    if not reason and health and health.status == "unhealthy" and len(items) == 2:
        batch = items[1].result.events
        first, second = items
        if (
            batch
            and first.tool == TOOL
            and second.tool == EVENTS
            and first.arguments == {"service_id": "order-service"}
            and valid_arguments(EVENTS, second.arguments, "order-service")
            and second.arguments["limit"] == MAX_EVENTS
            and first.result.outcome == second.result.outcome == "observed"
            and first.result.events is None
            and second.result.health is None
            and health.service_id == batch.service_id == "order-service"
            and all(e.service_id == health.service_id for e in batch.events)
            and len(set(ids)) == 2
            and first.invocation_id != second.invocation_id
        ):
            codes = {event.code for event in batch.events}
            now = datetime.now(UTC)
            recent = 0 <= (now - health.observed_at).total_seconds() <= 120 and all(
                0 <= (now - e.observed_at).total_seconds() <= 120 for e in batch.events
            )
            if (
                recent
                and "database_unreachable" in codes
                and "database_ok" not in codes
            ):
                return Conclusion(
                    outcome="supported",
                    reason="synthetic_database_unreachable",
                    evidence_ids=ids,
                    event_ids=[
                        e.event_id
                        for e in batch.events
                        if e.code == "database_unreachable"
                    ],
                )
            if "database_ok" in codes and "database_unreachable" in codes:
                reason = "contradictory_events"
    if not reason:
        reason = (
            "healthy_at_probe"
            if health and health.status == "healthy"
            else "insufficient_evidence"
        )
    return Conclusion(outcome="unresolved", reason=reason, evidence_ids=ids)


class Investigator:
    def __init__(
        self,
        client: DiagnosticClient,
        policy: Callable[[State], Choice | None] = choose,
        *,
        seconds: float = 8,
        max_steps: int = 2,
        model: DecisionAdapter | None = None,
    ) -> None:
        self._active = asyncio.Lock()
        self.seconds = seconds
        self.model = model
        adapter = RunnableLambda(policy)
        local_adapter = RunnableLambda(model.decide) if model else None

        async def decide(state: State, config: RunnableConfig) -> dict:
            loop = asyncio.get_running_loop()
            local = state["local"]
            ordinal = state["decisions"] + 1
            if local and (state["steps"] >= 2 or ordinal > 2):
                return {"choice": None}
            run_id = state["run_id"]
            path = config["configurable"]["repository"].path
            try:
                decision_store.reserve(path, run_id, ordinal, local)
            except AdapterFailure as exc:
                return {"reason": exc.category}
            began = loop.time()
            deadline = (
                min(state["deadline"], began + MODEL_SECONDS)
                if local
                else state["deadline"]
            )
            metrics = Measurements()
            reason, action, uncertain = "", None, False
            choice = None
            try:
                async with asyncio.timeout_at(deadline):
                    if loop.time() >= deadline:
                        raise TimeoutError
                    if local:
                        payload = project(state["symptom"], state["evidence"])
                        reply = await local_adapter.ainvoke(payload)
                        metrics = reply.metrics
                        proposed = reply.proposal.decision
                        choice = (
                            None if proposed.tool == "stop" else proposed.model_dump()
                        )
                    else:
                        choice = await adapter.ainvoke(deepcopy(state))
                    if loop.time() >= deadline:
                        raise TimeoutError
                    if choice is None:
                        action = "stop"
                    elif state["steps"] >= max_steps:
                        reason = "step_budget"
                    elif (
                        not isinstance(choice, dict)
                        or set(choice) != {"tool", "arguments"}
                        or choice["tool"] not in state["allowed"]
                        or not isinstance(choice["arguments"], dict)
                        or not valid_arguments(
                            choice["tool"], choice["arguments"], state["service_id"]
                        )
                    ):
                        reason = "invalid_choice"
                    else:
                        action = choice["tool"]
                        if any(e.tool == action for e in state["evidence"]):
                            reason = "duplicate_call"
                        elif action != (EVENTS if state["steps"] else TOOL) or (
                            action == EVENTS
                            and choice["arguments"]["limit"] != MAX_EVENTS
                        ):
                            reason = "invalid_order"
            except asyncio.CancelledError:
                decision_store.finish(
                    path,
                    run_id,
                    ordinal,
                    "interrupted",
                    None,
                    "execution_cancelled",
                    int((loop.time() - began) * 1000),
                    metrics,
                    uncertain=local,
                )
                raise
            except TimeoutError:
                reason, uncertain = (
                    ("model_timeout", True) if local else ("time_budget", False)
                )
            except AdapterFailure as exc:
                reason, uncertain, metrics = exc.category, exc.uncertain, exc.metrics
            except Exception:
                reason, uncertain = "unexpected_failure", local
            decision_store.finish(
                path,
                run_id,
                ordinal,
                "rejected" if reason else "accepted",
                action,
                reason or None,
                int((loop.time() - began) * 1000),
                metrics,
                uncertain=uncertain,
            )
            return {
                "choice": None if reason else choice,
                "reason": reason,
                "decisions": ordinal,
            }

        async def execute(state: State, config: RunnableConfig) -> dict:
            choice = state["choice"]
            try:
                async with asyncio.timeout_at(state["deadline"]):
                    if asyncio.get_running_loop().time() >= state["deadline"]:
                        raise TimeoutError
                    result = await client.invoke(choice["tool"], choice["arguments"])
                    if asyncio.get_running_loop().time() >= state["deadline"]:
                        raise TimeoutError
            except TimeoutError:
                result = ProbeResult(outcome="timeout")
            except Exception:
                # No transport exception or partial body can be interpreted as health.
                result = ProbeResult(outcome="unexpected_failure")
            item = Evidence(
                tool=choice["tool"], arguments=choice["arguments"], result=result
            )
            repo = config["configurable"]["repository"]
            repo.append_evidence(state["run_id"], item)
            return {
                "evidence": [*state["evidence"], item],
                "steps": state["steps"] + 1,
                "reason": "" if result.outcome == "observed" else result.outcome,
            }

        def finish(state: State, config: RunnableConfig) -> dict:
            repo = config["configurable"]["repository"]
            items = repo.read_run(state["incident_id"], state["run_id"]).evidence
            return {"conclusion": conclude(items, state.get("reason", ""))}

        graph = StateGraph(State)
        graph.add_node("decide", decide)
        graph.add_node("execute", execute)
        graph.add_node("finish", finish)
        graph.add_edge(START, "decide")
        graph.add_conditional_edges(
            "decide",
            lambda s: "execute"
            if s.get("choice") and not s.get("reason")
            else "finish",
        )
        graph.add_conditional_edges(
            "execute", lambda s: "finish" if s["reason"] else "decide"
        )
        graph.add_edge("finish", END)
        self.graph = graph.compile()

    async def investigate(
        self,
        incident_id: UUID,
        service_id: str,
        repository: IncidentRepository,
        *,
        legacy: bool = False,
        local: bool = False,
        symptom: str = "",
    ) -> Run:
        if local and (legacy or not self.model):
            raise ApiError(
                409, "local_mode_disabled", "Local model mode is unavailable."
            )
        if self._active.locked():
            raise ApiError(
                409, "investigator_busy", "An investigation is already active."
            )
        async with self._active:
            run_id = repository.start_run(
                incident_id, service_id, self.model if local else None
            )
            state: State = {
                "incident_id": incident_id,
                "run_id": run_id,
                "service_id": service_id,
                "local": local,
                "decisions": 0,
                "symptom": symptom,
                "steps": 0,
                "evidence": [],
                "allowed": (TOOL,) if legacy else (TOOL, EVENTS),
                "deadline": asyncio.get_running_loop().time()
                + (LOCAL_RUN_SECONDS if local else self.seconds),
            }
            try:
                with tracing_context(enabled=False):
                    final = await self.graph.ainvoke(
                        state,
                        config={
                            "recursion_limit": 10,
                            "configurable": {"repository": repository},
                        },
                    )
                items = final["evidence"]
                conclusion = final["conclusion"]
                status = "failed" if final.get("reason") else "completed"
            except asyncio.CancelledError:
                items = repository.read_run(incident_id, run_id).evidence
                repository.finish_run(
                    run_id, "interrupted", conclude(items, "execution_cancelled"), None
                )
                raise
            except Exception:
                items = repository.read_run(incident_id, run_id).evidence
                conclusion = conclude(items, "unexpected_failure")
                status = "failed"
            projection = None
            if legacy:
                result = (
                    items[0].result if items else ProbeResult(outcome="tool_failure")
                )
                if result.outcome in ("unexpected_failure", "invalid_request"):
                    result = ProbeResult(outcome="tool_failure")
                projection = Observation.from_result(incident_id, service_id, result)
                projection.run_id = run_id
                if items:
                    projection.observation_id = items[0].evidence_id
            repository.finish_run(run_id, status, conclusion, projection)
            return repository.read_run(incident_id, run_id)

    async def run(
        self, incident_id: UUID, service_id: str, repository: IncidentRepository
    ) -> Observation:
        result = await self.investigate(
            incident_id, service_id, repository, legacy=True
        )
        return repository.get_observation(incident_id, result.run_id)
