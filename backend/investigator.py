import asyncio
from typing import TypedDict
from uuid import UUID

from langchain_core.runnables import RunnableLambda
from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context

from .mcp_client import DiagnosticClient
from .errors import ApiError
from .observations import Observation, ProbeResult
from .repository import IncidentRepository


class InvestigationState(TypedDict, total=False):
    service_id: str
    result: ProbeResult


def scripted_request(state: InvestigationState) -> str:
    """The deterministic LangChain adapter forwards only the stored service ID."""
    return state["service_id"]


class Investigator:
    def __init__(self, client: DiagnosticClient) -> None:
        self._active = asyncio.Lock()
        request_health = RunnableLambda(scripted_request) | RunnableLambda(client.observe)

        async def observe(state: InvestigationState) -> InvestigationState:
            return {"result": await request_health.ainvoke(state)}

        graph = StateGraph(InvestigationState)
        graph.add_node("observe", observe)
        graph.add_edge(START, "observe")
        graph.add_edge("observe", END)
        self.graph = graph.compile()

    async def run(self, incident_id: UUID, service_id: str, repository: IncidentRepository) -> Observation:
        if self._active.locked():
            raise ApiError(409, "investigator_busy", "An investigation is already active.")
        async with self._active:
            with tracing_context(enabled=False):
                state = await self.graph.ainvoke({"service_id": service_id}, config={"recursion_limit": 2})
            observation = Observation.from_result(incident_id, service_id, state["result"])
            repository.save_observation(observation)
            return observation
