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


class Choice(TypedDict):
    tool: str
    arguments: dict


class State(TypedDict, total=False):
    run_id: UUID
    service_id: str
    allowed: tuple[str, ...]
    evidence: list[Evidence]
    steps: int
    deadline: float
    choice: Choice | None
    reason: str
    conclusion: Conclusion


def choose(state: State) -> Choice | None:
    if not state["evidence"]:
        return {"tool": TOOL, "arguments": {"service_id": state["service_id"]}}
    first = state["evidence"][0].result
    if (EVENTS in state["allowed"] and state["steps"] == 1 and first.health
            and first.health.status == "unhealthy"):
        return {"tool": EVENTS, "arguments": {"service_id": state["service_id"], "limit": MAX_EVENTS}}
    return None


def conclude(items: list[Evidence], reason: str = "") -> Conclusion:
    ids = [item.evidence_id for item in items]
    health = items[0].result.health if items else None
    if not reason and health and health.status == "unhealthy" and len(items) == 2:
        batch = items[1].result.events
        if batch:
            codes = {event.code for event in batch.events}
            now = datetime.now(UTC)
            recent = (0 <= (now - health.observed_at).total_seconds() <= 120
                      and all(0 <= (now - e.observed_at).total_seconds() <= 120 for e in batch.events))
            if recent and "database_unreachable" in codes and "database_ok" not in codes:
                return Conclusion(outcome="supported", reason="synthetic_database_unreachable", evidence_ids=ids,
                                  event_ids=[e.event_id for e in batch.events if e.code == "database_unreachable"])
            if "database_ok" in codes and "database_unreachable" in codes:
                reason = "contradictory_events"
    if not reason:
        reason = "healthy_at_probe" if health and health.status == "healthy" else "insufficient_evidence"
    return Conclusion(outcome="unresolved", reason=reason, evidence_ids=ids)


class Investigator:
    def __init__(self, client: DiagnosticClient, policy: Callable[[State], Choice | None] = choose,
                 *, seconds: float = 8, max_steps: int = 2) -> None:
        self._active = asyncio.Lock()
        self.seconds = seconds
        adapter = RunnableLambda(policy)

        async def decide(state: State) -> dict:
            try:
                async with asyncio.timeout_at(state["deadline"]):
                    choice = await adapter.ainvoke(deepcopy(state))
            except TimeoutError:
                return {"reason": "time_budget"}
            if choice is None:
                return {"choice": None}
            if state["steps"] >= max_steps:
                return {"reason": "step_budget"}
            if (not isinstance(choice, dict) or set(choice) != {"tool", "arguments"}
                    or choice["tool"] not in state["allowed"] or not isinstance(choice["arguments"], dict)
                    or not valid_arguments(choice["tool"], choice["arguments"], state["service_id"])):
                return {"reason": "invalid_choice"}
            if any(item.tool == choice["tool"] and item.arguments == choice["arguments"] for item in state["evidence"]):
                return {"reason": "duplicate_call"}
            return {"choice": choice}

        async def execute(state: State, config: RunnableConfig) -> dict:
            choice = state["choice"]
            try:
                async with asyncio.timeout_at(state["deadline"]):
                    result = await client.invoke(choice["tool"], choice["arguments"])
            except TimeoutError:
                result = ProbeResult(outcome="timeout")
            except Exception:
                # No transport exception or partial body can be interpreted as health.
                result = ProbeResult(outcome="unexpected_failure")
            item = Evidence(tool=choice["tool"], arguments=choice["arguments"], result=result)
            repo = config["configurable"]["repository"]
            repo.append_evidence(state["run_id"], item)
            return {"evidence": [*state["evidence"], item], "steps": state["steps"] + 1,
                    "reason": "" if result.outcome == "observed" else result.outcome}

        def finish(state: State) -> dict:
            return {"conclusion": conclude(state["evidence"], state.get("reason", ""))}

        graph = StateGraph(State)
        graph.add_node("decide", decide)
        graph.add_node("execute", execute)
        graph.add_node("finish", finish)
        graph.add_edge(START, "decide")
        graph.add_conditional_edges("decide", lambda s: "execute" if s.get("choice") and not s.get("reason") else "finish")
        graph.add_conditional_edges("execute", lambda s: "finish" if s["reason"] else "decide")
        graph.add_edge("finish", END)
        self.graph = graph.compile()

    async def investigate(self, incident_id: UUID, service_id: str, repository: IncidentRepository,
                          *, legacy: bool = False) -> Run:
        if self._active.locked():
            raise ApiError(409, "investigator_busy", "An investigation is already active.")
        async with self._active:
            run_id = repository.start_run(incident_id, service_id)
            state: State = {"run_id": run_id, "service_id": service_id, "steps": 0, "evidence": [],
                            "allowed": (TOOL,) if legacy else (TOOL, EVENTS),
                            "deadline": asyncio.get_running_loop().time() + self.seconds}
            try:
                with tracing_context(enabled=False):
                    final = await self.graph.ainvoke(state, config={"recursion_limit": 10,
                        "configurable": {"repository": repository}})
                items = final["evidence"]
                conclusion = final["conclusion"]
                status = "failed" if final.get("reason") else "completed"
            except asyncio.CancelledError:
                items = repository.read_run(incident_id, run_id).evidence
                repository.finish_run(run_id, "interrupted", conclude(items, "execution_cancelled"), None)
                raise
            except Exception:
                items = repository.read_run(incident_id, run_id).evidence
                conclusion = conclude(items, "unexpected_failure")
                status = "failed"
            projection = None
            if legacy:
                result = items[0].result if items else ProbeResult(outcome="tool_failure")
                if result.outcome in ("unexpected_failure", "invalid_request"):
                    result = ProbeResult(outcome="tool_failure")
                projection = Observation.from_result(incident_id, service_id, result)
                projection.run_id = run_id
                if items:
                    projection.observation_id = items[0].evidence_id
            repository.finish_run(run_id, status, conclusion, projection)
            return repository.read_run(incident_id, run_id)

    async def run(self, incident_id: UUID, service_id: str, repository: IncidentRepository) -> Observation:
        result = await self.investigate(incident_id, service_id, repository, legacy=True)
        return repository.get_observation(incident_id, result.run_id)
