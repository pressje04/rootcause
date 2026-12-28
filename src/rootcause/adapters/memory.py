"""Latest process-local checkpoint per investigation, with a single writer."""

from rootcause.application.snapshots import InvestigationSnapshot
from rootcause.domain.identifiers import require_type
from rootcause.domain.investigation import InvestigationId


class InMemoryInvestigationStore:
    def __init__(self) -> None:
        self._snapshots: dict[InvestigationId, InvestigationSnapshot] = {}

    def save(self, snapshot: InvestigationSnapshot) -> None:
        # Keep exact reservation objects for declaration and settlement identity.
        require_type(snapshot, InvestigationSnapshot, "snapshot")
        self._snapshots[snapshot.investigation_id] = snapshot

    def load(self, investigation_id: InvestigationId) -> InvestigationSnapshot | None:
        require_type(investigation_id, InvestigationId, "investigation ID")
        return self._snapshots.get(investigation_id)
