"""
Profit Wallet Extractor Repository - Database operations.
"""

from datetime import datetime
from decimal import Decimal
from typing import Any, Optional

from sqlalchemy import text, func
from sqlalchemy.dialects.postgresql import insert

from libs.db import get_session
from libs.logging import get_logger
from libs.models import WalletMarketPnl, ProfitWalletPool
from libs.time_utils import utc_now, days_ago

logger = get_logger(__name__)


class ProfitWalletRepo:
    """Repository for profit wallet operations."""
    
    def upsert_wallet_market_pnl(
        self,
        wallet_id: str,
        market_id: str,
        pnl_data: dict[str, Any],
    ) -> None:
        """
        Upsert single wallet market PnL.
        
        Args:
            wallet_id: Wallet address
            market_id: Market identifier
            pnl_data: PnL data dict
        """
        with get_session() as session:
            data = {
                "wallet_id": wallet_id,
                "market_id": market_id,
                **pnl_data,
                "updated_at": utc_now(),
            }
            
            stmt = insert(WalletMarketPnl).values(**data).on_conflict_do_update(
                index_elements=["wallet_id", "market_id"],
                set_={
                    k: v for k, v in data.items()
                    if k not in ("wallet_id", "market_id", "created_at")
                }
            )
            session.execute(stmt)
            session.commit()
    
    def upsert_wallet_market_pnls(
        self,
        pnl_records: list[dict[str, Any]],
    ) -> int:
        """
        Upsert multiple wallet market PnLs.
        
        Args:
            pnl_records: List of PnL data dicts
        
        Returns:
            Number of records upserted
        """
        if not pnl_records:
            return 0
        
        with get_session() as session:
            for record in pnl_records:
                record["updated_at"] = utc_now()
                
                stmt = insert(WalletMarketPnl).values(**record).on_conflict_do_update(
                    index_elements=["wallet_id", "market_id"],
                    set_={
                        k: v for k, v in record.items()
                        if k not in ("wallet_id", "market_id", "created_at")
                    }
                )
                session.execute(stmt)
            
            session.commit()
            
            logger.info(
                "wallet_market_pnls_upserted",
                count=len(pnl_records),
            )
            
            return len(pnl_records)
    
    def get_wallet_pnl_for_market(
        self,
        market_id: str,
    ) -> list[WalletMarketPnl]:
        """Get all wallet PnLs for a market."""
        with get_session() as session:
            return session.query(WalletMarketPnl).filter(
                WalletMarketPnl.market_id == market_id
            ).all()
    
    def get_wallet_pnls(
        self,
        wallet_id: str,
        lookback_days: Optional[int] = None,
    ) -> list[WalletMarketPnl]:
        """Get all market PnLs for a wallet."""
        with get_session() as session:
            query = session.query(WalletMarketPnl).filter(
                WalletMarketPnl.wallet_id == wallet_id
            )
            
            if lookback_days:
                cutoff = days_ago(lookback_days)
                query = query.filter(WalletMarketPnl.last_trade_ts >= cutoff)
            
            return query.all()
    
    def refresh_profit_wallet_pool(self) -> int:
        """
        Refresh the profit wallet pool from wallet_market_pnl.
        
        Aggregates PnL by wallet and updates profit_wallet_pool.
        
        Returns:
            Number of wallets in pool
        """
        with get_session() as session:
            # Get aggregated stats for each wallet
            now = utc_now()
            cutoff_7d = days_ago(7)
            cutoff_30d = days_ago(30)
            cutoff_90d = days_ago(90)
            
            # Aggregate query
            aggregated = session.execute(text("""
                SELECT 
                    wallet_id,
                    COUNT(DISTINCT market_id) as source_markets_count,
                    SUM(pnl) as total_pnl,
                    SUM(CASE WHEN last_trade_ts >= :cutoff_7d THEN pnl ELSE 0 END) as profit_7d,
                    SUM(CASE WHEN last_trade_ts >= :cutoff_30d THEN pnl ELSE 0 END) as profit_30d,
                    SUM(CASE WHEN last_trade_ts >= :cutoff_90d THEN pnl ELSE 0 END) as profit_90d,
                    AVG(roi) as avg_roi,
                    SUM(CASE WHEN pnl > 0 THEN 1 ELSE 0 END)::FLOAT / 
                        NULLIF(COUNT(*), 0) as win_rate
                FROM wallet_market_pnl
                WHERE pnl > 0
                GROUP BY wallet_id
                HAVING SUM(pnl) > 0
            """), {
                "cutoff_7d": cutoff_7d,
                "cutoff_30d": cutoff_30d,
                "cutoff_90d": cutoff_90d,
            }).fetchall()
            
            count = 0
            for row in aggregated:
                data = {
                    "wallet_id": row.wallet_id,
                    "source_markets_count": row.source_markets_count,
                    "total_pnl": row.total_pnl or 0,
                    "profit_7d": row.profit_7d or 0,
                    "profit_30d": row.profit_30d or 0,
                    "profit_90d": row.profit_90d or 0,
                    "avg_roi": row.avg_roi or 0,
                    "win_rate": row.win_rate or 0,
                    "updated_at": now,
                }
                
                stmt = insert(ProfitWalletPool).values(**data).on_conflict_do_update(
                    index_elements=["wallet_id"],
                    set_={
                        k: v for k, v in data.items()
                        if k not in ("wallet_id", "created_at")
                    }
                )
                session.execute(stmt)
                count += 1
            
            session.commit()
            
            logger.info(
                "profit_wallet_pool_refreshed",
                count=count,
            )
            
            return count
    
    def get_profit_wallet_pool(
        self,
        limit: int = 1000,
        min_profit: Optional[Decimal] = None,
        updated_after: Optional[datetime] = None,
    ) -> list[ProfitWalletPool]:
        """
        Get wallets from profit pool.
        
        Args:
            limit: Max wallets to return
            min_profit: Minimum profit filter
            updated_after: Filter by update time
        
        Returns:
            List of ProfitWalletPool objects
        """
        with get_session() as session:
            query = session.query(ProfitWalletPool)
            
            if min_profit:
                query = query.filter(ProfitWalletPool.profit_30d >= min_profit)
            
            if updated_after:
                query = query.filter(ProfitWalletPool.updated_at >= updated_after)
            
            return query.order_by(
                ProfitWalletPool.profit_30d.desc()
            ).limit(limit).all()
    
    def get_wallet_ids_from_pool(
        self,
        limit: int = 1000,
    ) -> list[str]:
        """Get wallet IDs from profit pool."""
        with get_session() as session:
            wallets = session.query(ProfitWalletPool.wallet_id).order_by(
                ProfitWalletPool.profit_30d.desc()
            ).limit(limit).all()
            
            return [w.wallet_id for w in wallets]
    
    def count_profit_wallets(self) -> int:
        """Count wallets in profit pool."""
        with get_session() as session:
            return session.query(ProfitWalletPool).count()
