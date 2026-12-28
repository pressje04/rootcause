"""Shared response semantics for the synchronous M1 ports."""

from enum import Enum


class ObservationOrigin(Enum):
    SCRIPTED = "scripted"


class CorrelationError(ValueError):
    """An internally valid response belongs to different outstanding work."""
