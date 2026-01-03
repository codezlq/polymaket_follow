"""
Signal Watcher Client - External interface.
"""

from datetime import datetime
from typing import Any, Optional

from services.signal_watcher.service import SignalWatcherService
from services.signal_watcher.repo import SignalWatcherRepo


class SignalWatcherClient:
    """
    Client for accessing signal watcher functionality.
    """
    
    def __init__(self, service: Optional[SignalWatcherService] = None):
        self._service = service
        self._repo = SignalWatcherRepo()
    
    @property
    def service(self) -> SignalWatcherService:
        if self._service is None:
            self._service = SignalWatcherService()
        return self._service
    
    def get_recent_events(
        self,
        market_id: Optional[str] = None,
        wallet_id: Optional[str] = None,
        since_ts: Optional[datetime] = None,
        limit: int = 1000,
    ) -> list[dict[str, Any]]:
        """Get recent trade events."""
        events = self._repo.get_recent_events(
            market_id=market_id,
            wallet_id=wallet_id,
            since_ts=since_ts,
            limit=limit,
        )
        
        return [
            {
                "event_id": e.event_id,
                "wallet_id": e.wallet_id,
                "market_id": e.market_id,
                "outcome_id": e.outcome_id,
                "side": e.side,
                "price": float(e.price),
                "size": float(e.size),
                "notional": float(e.notional),
                "ts": e.ts,
            }
            for e in events
        ]
    
    def get_events_for_aggregation(
        self,
        market_id: str,
        outcome_id: Optional[str],
        side: str,
        window_start: datetime,
        window_end: datetime,
    ) -> list[dict[str, Any]]:
        """Get events for signal aggregation."""
        events = self._repo.get_events_in_window(
            market_id=market_id,
            outcome_id=outcome_id,
            side=side,
            window_start=window_start,
            window_end=window_end,
        )
        
        return [
            {
                "event_id": e.event_id,
                "wallet_id": e.wallet_id,
                "ts": e.ts,
                "notional": float(e.notional),
            }
            for e in events
        ]
    
    def poll_wallets(self) -> dict[str, Any]:
        """Trigger wallet polling."""
        return self.service.poll_all_wallets()
    
    def count_events(
        self,
        since_ts: Optional[datetime] = None,
    ) -> int:
        """Count events."""
        return self._repo.count_events(since_ts=since_ts)
