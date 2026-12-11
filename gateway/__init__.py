"""Local-first, default-deny operational telemetry gateway."""

from .service import GatewayService, Principal
from .store import Event, GatewayError, SQLiteStore

__all__ = ["Event", "GatewayError", "GatewayService", "Principal", "SQLiteStore"]
