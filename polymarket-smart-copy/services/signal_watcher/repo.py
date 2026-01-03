"""
Signal Watcher Repository - Database operations for trade events.
"""

from datetime import datetime
from typing import Any, Optional

from sqlalchemy.dialects.postgresql import insert

from libs.db import get_session
from libs.logging import get_logger
from libs.models import WalletTradeEvent
from libs.time_utils import utc_now, days_ago

logger = get_logger(__name__)


class SignalWatcherRepo:
    """Repository for wallet trade event operations."""
    
    def upsert_event(self, event_data: dict[str, Any]) -> bool:
        """
        Upsert a single trade event.
        
        Uses event_id as idempotency key.
        
        Args:
            event_data: Event data dict with event_id
        
        Returns:
            True if inserted (new), False if updated (existing)
        """
        with get_session() as session:
            # Check if exists
            existing = session.query(WalletTradeEvent).filter(
                WalletTradeEvent.event_id == event_data["event_id"]
            ).first()
            
            if existing:
                # Already exists, skip (idempotent)
                return False
            
            # Insert new
            event = WalletTradeEvent(**event_data)
            session.add(event)
            session.commit()
            return True
    
    def upsert_events_batch(self, events: list[dict[str, Any]]) -> int:
        """
        Upsert multiple trade events.
        
        Args:
            events: List of event dicts
        
        Returns:
            Number of new events inserted
        """
        if not events:
            return 0
        
        new_count = 0
        
        with get_session() as session:
            for event_data in events:
                stmt = insert(WalletTradeEvent).values(**event_data).on_conflict_do_nothing(
                    index_elements=["event_id"]
                )
                result = session.execute(stmt)
                if result.rowcount > 0:
                    new_count += 1
            
            session.commit()
            
            if new_count > 0:
                logger.info(
                    "trade_events_inserted",
                    new_count=new_count,
                    total=len(events),
                )
            
            return new_count
    
    def get_recent_events(
        self,
        market_id: Optional[str] = None,
        wallet_id: Optional[str] = None,
        since_ts: Optional[datetime] = None,
        limit: int = 1000,
        exclude_suspicious: bool = True,
    ) -> list[WalletTradeEvent]:
        """
        Get recent trade events.
        
        Args:
            market_id: Filter by market
            wallet_id: Filter by wallet
            since_ts: Filter by time
            limit: Max results
            exclude_suspicious: Exclude suspicious events
        
        Returns:
            List of WalletTradeEvent objects
        """
        with get_session() as session:
            query = session.query(WalletTradeEvent)
            
            if market_id:
                query = query.filter(WalletTradeEvent.market_id == market_id)
            
            if wallet_id:
                query = query.filter(WalletTradeEvent.wallet_id == wallet_id)
            
            if since_ts:
                query = query.filter(WalletTradeEvent.ts >= since_ts)
            
            if exclude_suspicious:
                query = query.filter(WalletTradeEvent.is_suspicious == False)
            
            return query.order_by(
                WalletTradeEvent.ts.desc()
            ).limit(limit).all()
    
    def get_events_in_window(
        self,
        market_id: str,
        outcome_id: Optional[str],
        side: str,
        window_start: datetime,
        window_end: datetime,
        exclude_suspicious: bool = True,
    ) -> list[WalletTradeEvent]:
        """
        Get events within a time window for signal aggregation.
        
        Args:
            market_id: Market identifier
            outcome_id: Outcome identifier
            side: BUY or SELL
            window_start: Window start time
            window_end: Window end time
            exclude_suspicious: Exclude suspicious events
        
        Returns:
            List of WalletTradeEvent objects
        """
        with get_session() as session:
            query = session.query(WalletTradeEvent).filter(
                WalletTradeEvent.market_id == market_id,
                WalletTradeEvent.side == side,
                WalletTradeEvent.ts >= window_start,
                WalletTradeEvent.ts <= window_end,
            )
            
            if outcome_id:
                query = query.filter(WalletTradeEvent.outcome_id == outcome_id)
            
            if exclude_suspicious:
                query = query.filter(WalletTradeEvent.is_suspicious == False)
            
            return query.order_by(WalletTradeEvent.ts).all()
    
    def mark_suspicious(
        self,
        event_id: str,
        reason: str,
    ) -> bool:
        """Mark an event as suspicious."""
        with get_session() as session:
            result = session.query(WalletTradeEvent).filter(
                WalletTradeEvent.event_id == event_id
            ).update({
                "is_suspicious": True,
                "suspicious_reason": reason,
            })
            session.commit()
            return result > 0
    
    def count_events(
        self,
        since_ts: Optional[datetime] = None,
        wallet_id: Optional[str] = None,
    ) -> int:
        """Count events."""
        with get_session() as session:
            query = session.query(WalletTradeEvent)
            
            if since_ts:
                query = query.filter(WalletTradeEvent.ts >= since_ts)
            
            if wallet_id:
                query = query.filter(WalletTradeEvent.wallet_id == wallet_id)
            
            return query.count()
