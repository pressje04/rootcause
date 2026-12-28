"""Synchronous M1 capabilities. The caller owns admission, settlement and policy."""

from typing import Protocol

from rootcause.domain.investigation import InvestigationId

from .execution import ExecutionRequest, ExecutionResponse
from .reasoning import ReasoningRequest, ReasoningResponse
from .snapshots import InvestigationSnapshot


class ReasoningPort(Protocol):
    def reason(self, request: ReasoningRequest) -> ReasoningResponse: ...


class ExecutionPort(Protocol):
    def execute(self, request: ExecutionRequest) -> ExecutionResponse: ...


class InvestigationStore(Protocol):
    def save(self, snapshot: InvestigationSnapshot) -> None: ...
    def load(
        self, investigation_id: InvestigationId
    ) -> InvestigationSnapshot | None: ...
