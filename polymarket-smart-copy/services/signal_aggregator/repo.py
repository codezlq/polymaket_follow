"""
Signal Aggregator Repository - Database operations for signals.
"""

from datetime import datetime
from decimal import Decimal
from typing import Any, Optional

from sqlalchemy.dialects.postgresql import insert

from libs.db import get_session
from libs.logging import get_logger
from libs.models import Signal
from libs.time_utils import utc_now

logger = get_logger(__name__)


class SignalRepo:
    """Repository for signal operations."""
    
    def upsert_signal(self, signal_data: dict[str, Any]) -> bool:
        """
        Upsert a signal.
        
        Uses signal_id as idempotency key.
        
        Args:
            signal_data: Signal data dict
        
        Returns:
            True if inserted (new), False if updated/exists
        """
        with get_session() as session:
            stmt = insert(Signal).values(**signal_data).on_conflict_do_update(
                index_elements=["signal_id"],
                set_={
                    k: v for k, v in signal_data.items()
                    if k not in ("signal_id", "created_at")
                }
            )
            result = session.execute(stmt)
            session.commit()
            return result.rowcount > 0
    
    def get_signal(self, signal_id: str) -> Optional[Signal]:
        """Get signal by ID."""
        with get_session() as session:
            return session.query(Signal).filter(
                Signal.signal_id == signal_id
            ).first()
    
    def get_signals(
        self,
        status: Optional[str] = None,
        market_id: Optional[str] = None,
        since_ts: Optional[datetime] = None,
        limit: int = 100,
    ) -> list[Signal]:
        """
        Get signals with filters.
        
        Args:
            status: Filter by status
            market_id: Filter by market
            since_ts: Filter by creation time
            limit: Max results
        
        Returns:
            List of Signal objects
        """
        with get_session() as session:
            query = session.query(Signal)
            
            if status:
                query = query.filter(Signal.status == status)
            
            if market_id:
                query = query.filter(Signal.market_id == market_id)
            
            if since_ts:
                query = query.filter(Signal.created_at >= since_ts)
            
            return query.order_by(
                Signal.created_at.desc()
            ).limit(limit).all()
    
    def get_new_signals(self, limit: int = 100) -> list[Signal]:
        """Get signals with NEW status."""
        return self.get_signals(status="NEW", limit=limit)
    
    def update_signal_status(
        self,
        signal_id: str,
        status: str,
    ) -> bool:
        """Update signal status."""
        with get_session() as session:
            result = session.query(Signal).filter(
                Signal.signal_id == signal_id
            ).update({
                "status": status,
                "updated_at": utc_now(),
            })
            session.commit()
            return result > 0
    
    def expire_old_signals(
        self,
        expire_before: datetime,
    ) -> int:
        """Expire signals older than threshold."""
        with get_session() as session:
            result = session.query(Signal).filter(
                Signal.status == "NEW",
                Signal.window_end_ts < expire_before,
            ).update({
                "status": "EXPIRED",
                "expired_at": utc_now(),
                "updated_at": utc_now(),
            })
            session.commit()
            
            if result > 0:
                logger.info("signals_expired", count=result)
            
            return result
    
    def count_signals(
        self,
        status: Optional[str] = None,
        since_ts: Optional[datetime] = None,
    ) -> int:
        """Count signals."""
        with get_session() as session:
            query = session.query(Signal)
            
            if status:
                query = query.filter(Signal.status == status)
            
            if since_ts:
                query = query.filter(Signal.created_at >= since_ts)
            
            return query.count()
