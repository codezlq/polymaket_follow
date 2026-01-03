"""
Signal Aggregator Client - External interface.
"""

from datetime import datetime
from typing import Any, Optional

from services.signal_aggregator.service import SignalAggregatorService
from services.signal_aggregator.repo import SignalRepo


class SignalAggregatorClient:
    """Client for signal aggregator functionality."""
    
    def __init__(self, service: Optional[SignalAggregatorService] = None):
        self._service = service
        self._repo = SignalRepo()
    
    @property
    def service(self) -> SignalAggregatorService:
        if self._service is None:
            self._service = SignalAggregatorService()
        return self._service
    
    def get_signals(
        self,
        status: Optional[str] = None,
        market_id: Optional[str] = None,
        since_ts: Optional[datetime] = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """Get signals."""
        signals = self._repo.get_signals(
            status=status,
            market_id=market_id,
            since_ts=since_ts,
            limit=limit,
        )
        
        return [
            {
                "signal_id": s.signal_id,
                "market_id": s.market_id,
                "outcome_id": s.outcome_id,
                "side": s.side,
                "wallet_count": len(s.wallet_ids_dedup or s.wallet_ids),
                "suggested_notional": float(s.suggested_notional),
                "status": s.status,
                "created_at": s.created_at,
            }
            for s in signals
        ]
    
    def get_new_signals(self, limit: int = 100) -> list[dict[str, Any]]:
        """Get signals with NEW status."""
        return self.get_signals(status="NEW", limit=limit)
    
    def get_signal(self, signal_id: str) -> Optional[dict[str, Any]]:
        """Get specific signal."""
        signal = self._repo.get_signal(signal_id)
        if signal:
            return {
                "signal_id": signal.signal_id,
                "market_id": signal.market_id,
                "outcome_id": signal.outcome_id,
                "side": signal.side,
                "wallet_ids": signal.wallet_ids,
                "wallet_ids_dedup": signal.wallet_ids_dedup,
                "suggested_notional": float(signal.suggested_notional),
                "status": signal.status,
            }
        return None
    
    def update_signal_status(self, signal_id: str, status: str) -> bool:
        """Update signal status."""
        return self._repo.update_signal_status(signal_id, status)
    
    def aggregate_signals(self) -> dict[str, Any]:
        """Trigger signal aggregation."""
        return self.service.process_signals()
    
    def count_signals(
        self,
        status: Optional[str] = None,
        since_ts: Optional[datetime] = None,
    ) -> int:
        """Count signals."""
        return self._repo.count_signals(status=status, since_ts=since_ts)
