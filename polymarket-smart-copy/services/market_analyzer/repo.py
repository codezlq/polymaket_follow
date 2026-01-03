"""
Market Analyzer Repository - Database operations for markets.
"""

from datetime import datetime
from decimal import Decimal
from typing import Any, Optional

from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert

from libs.db import get_session
from libs.logging import get_logger
from libs.models import Market
from libs.schemas import MarketDTO, MarketStatus
from libs.time_utils import utc_now, days_ago

logger = get_logger(__name__)


class MarketRepo:
    """Repository for market operations."""
    
    def upsert_market(self, market_data: dict[str, Any]) -> None:
        """
        Upsert a single market.
        
        Args:
            market_data: Market data dict
        """
        with get_session() as session:
            stmt = insert(Market).values(**market_data).on_conflict_do_update(
                index_elements=["market_id"],
                set_={
                    k: v for k, v in market_data.items() 
                    if k != "market_id" and k != "created_at"
                }
            )
            session.execute(stmt)
            session.commit()
    
    def upsert_markets(self, markets: list[dict[str, Any]]) -> int:
        """
        Upsert multiple markets.
        
        Args:
            markets: List of market data dicts
        
        Returns:
            Number of markets upserted
        """
        if not markets:
            return 0
        
        with get_session() as session:
            for market_data in markets:
                stmt = insert(Market).values(**market_data).on_conflict_do_update(
                    index_elements=["market_id"],
                    set_={
                        k: v for k, v in market_data.items() 
                        if k != "market_id" and k != "created_at"
                    }
                )
                session.execute(stmt)
            
            session.commit()
            
            logger.info(
                "markets_upserted",
                count=len(markets),
            )
            
            return len(markets)
    
    def get_market(self, market_id: str) -> Optional[Market]:
        """Get market by ID."""
        with get_session() as session:
            return session.query(Market).filter(
                Market.market_id == market_id
            ).first()
    
    def get_markets_by_status(
        self,
        status: str,
        category: Optional[str] = None,
        limit: int = 100,
    ) -> list[Market]:
        """
        Get markets by status.
        
        Args:
            status: Market status (active/resolved/closed)
            category: Optional category filter
            limit: Max results
        
        Returns:
            List of Market objects
        """
        with get_session() as session:
            query = session.query(Market).filter(Market.status == status)
            
            if category:
                query = query.filter(Market.category == category)
            
            return query.limit(limit).all()
    
    def get_recent_resolved(
        self,
        n: int = 10,
        lookback_days: int = 90,
        category: Optional[str] = None,
    ) -> list[Market]:
        """
        Get recently resolved markets.
        
        Args:
            n: Number of most recent to return
            lookback_days: Days to look back
            category: Optional category filter
        
        Returns:
            List of Market objects
        """
        cutoff = days_ago(lookback_days)
        
        with get_session() as session:
            query = session.query(Market).filter(
                Market.status == "resolved",
                Market.resolve_time >= cutoff,
            )
            
            if category:
                query = query.filter(Market.category == category)
            
            return query.order_by(Market.resolve_time.desc()).limit(n).all()
    
    def get_hot_active(
        self,
        top_k: int = 50,
        category: Optional[str] = None,
    ) -> list[Market]:
        """
        Get top active markets by hot_score.
        
        Args:
            top_k: Number of top markets to return
            category: Optional category filter
        
        Returns:
            List of Market objects
        """
        with get_session() as session:
            query = session.query(Market).filter(
                Market.status == "active",
            )
            
            if category:
                query = query.filter(Market.category == category)
            
            return query.order_by(Market.hot_score.desc()).limit(top_k).all()
    
    def get_all_resolved_markets(
        self,
        lookback_days: int = 90,
        category: Optional[str] = None,
    ) -> list[Market]:
        """
        Get all resolved markets within lookback period.
        
        Args:
            lookback_days: Days to look back
            category: Optional category filter
        
        Returns:
            List of Market objects
        """
        cutoff = days_ago(lookback_days)
        
        with get_session() as session:
            query = session.query(Market).filter(
                Market.status == "resolved",
                Market.resolve_time >= cutoff,
            )
            
            if category:
                query = query.filter(Market.category == category)
            
            return query.order_by(Market.resolve_time.desc()).all()
    
    def count_markets(
        self,
        status: Optional[str] = None,
        category: Optional[str] = None,
    ) -> int:
        """Count markets with optional filters."""
        with get_session() as session:
            query = session.query(Market)
            
            if status:
                query = query.filter(Market.status == status)
            if category:
                query = query.filter(Market.category == category)
            
            return query.count()
