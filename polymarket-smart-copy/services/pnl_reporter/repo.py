"""
PnL Reporter Repository - Database operations.
"""

from datetime import datetime
from decimal import Decimal
from typing import Any, Optional

from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert

from libs.db import get_session
from libs.logging import get_logger
from libs.models import PnlSnapshot, Order, Fill, Position, Signal
from libs.time_utils import utc_now, days_ago

logger = get_logger(__name__)


class PnlRepo:
    """Repository for PnL operations."""
    
    def create_snapshot(self, snapshot_data: dict[str, Any]) -> bool:
        """
        Create PnL snapshot.
        
        Args:
            snapshot_data: Snapshot data
        
        Returns:
            True if created
        """
        with get_session() as session:
            stmt = insert(PnlSnapshot).values(**snapshot_data).on_conflict_do_update(
                index_elements=["as_of_ts"],
                set_={
                    k: v for k, v in snapshot_data.items()
                    if k != "as_of_ts"
                }
            )
            session.execute(stmt)
            session.commit()
            return True
    
    def get_latest_snapshot(self) -> Optional[PnlSnapshot]:
        """Get most recent snapshot."""
        with get_session() as session:
            return session.query(PnlSnapshot).order_by(
                PnlSnapshot.as_of_ts.desc()
            ).first()
    
    def get_snapshots(
        self,
        since_ts: Optional[datetime] = None,
        limit: int = 100,
    ) -> list[PnlSnapshot]:
        """Get snapshots."""
        with get_session() as session:
            query = session.query(PnlSnapshot)
            
            if since_ts:
                query = query.filter(PnlSnapshot.as_of_ts >= since_ts)
            
            return query.order_by(
                PnlSnapshot.as_of_ts.desc()
            ).limit(limit).all()
    
    def get_aggregated_stats(
        self,
        since_ts: Optional[datetime] = None,
    ) -> dict[str, Any]:
        """
        Get aggregated statistics.
        
        Args:
            since_ts: Start time for aggregation
        
        Returns:
            Stats dict
        """
        with get_session() as session:
            # Count signals
            signal_query = session.query(Signal)
            if since_ts:
                signal_query = signal_query.filter(Signal.created_at >= since_ts)
            signal_count = signal_query.count()
            
            # Count orders
            order_query = session.query(Order)
            if since_ts:
                order_query = order_query.filter(Order.created_at >= since_ts)
            order_count = order_query.count()
            
            # Count fills
            fill_query = session.query(Fill)
            if since_ts:
                fill_query = fill_query.filter(Fill.ts >= since_ts)
            fill_count = fill_query.count()
            
            # Positions
            positions = session.query(Position).filter(
                Position.status == "OPEN"
            ).all()
            
            total_realized_pnl = sum(float(p.realized_pnl) for p in positions)
            total_unrealized_pnl = sum(float(p.unrealized_pnl) for p in positions)
            
            return {
                "signal_count": signal_count,
                "order_count": order_count,
                "fill_count": fill_count,
                "position_count": len(positions),
                "realized_pnl": total_realized_pnl,
                "unrealized_pnl": total_unrealized_pnl,
                "total_pnl": total_realized_pnl + total_unrealized_pnl,
            }
    
    def get_pnl_by_market(
        self,
        since_ts: Optional[datetime] = None,
    ) -> dict[str, dict[str, Any]]:
        """Get PnL breakdown by market."""
        with get_session() as session:
            positions = session.query(Position).all()
            
            by_market = {}
            for p in positions:
                if p.market_id not in by_market:
                    by_market[p.market_id] = {
                        "realized_pnl": 0,
                        "unrealized_pnl": 0,
                        "position_count": 0,
                    }
                
                by_market[p.market_id]["realized_pnl"] += float(p.realized_pnl)
                by_market[p.market_id]["unrealized_pnl"] += float(p.unrealized_pnl)
                by_market[p.market_id]["position_count"] += 1
            
            return by_market
    
    def get_pnl_by_signal(
        self,
        since_ts: Optional[datetime] = None,
    ) -> dict[str, dict[str, Any]]:
        """Get PnL breakdown by signal."""
        with get_session() as session:
            # Join orders to fills to positions
            result = session.execute(text("""
                SELECT 
                    o.signal_id,
                    COUNT(DISTINCT o.order_id) as order_count,
                    COUNT(f.fill_id) as fill_count,
                    SUM(f.notional) as total_notional
                FROM orders o
                LEFT JOIN fills f ON o.order_id = f.order_id
                WHERE o.signal_id IS NOT NULL
                GROUP BY o.signal_id
            """)).fetchall()
            
            by_signal = {}
            for row in result:
                by_signal[row.signal_id] = {
                    "order_count": row.order_count,
                    "fill_count": row.fill_count,
                    "total_notional": float(row.total_notional or 0),
                }
            
            return by_signal
