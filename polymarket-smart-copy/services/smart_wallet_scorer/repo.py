"""
Smart Wallet Scorer Repository - Database operations.
"""

from datetime import datetime
from decimal import Decimal
from typing import Any, Optional

from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert

from libs.db import get_session
from libs.logging import get_logger
from libs.models import SmartWallet
from libs.time_utils import utc_now

logger = get_logger(__name__)


class SmartWalletRepo:
    """Repository for smart wallet operations."""
    
    def upsert_smart_wallet(
        self,
        wallet_id: str,
        smart_score: Decimal,
        tier: Optional[str],
        is_copy_allowed: bool,
        reason_tags: list[str],
        feature_snapshot: Optional[dict] = None,
        score_breakdown: Optional[dict] = None,
    ) -> None:
        """
        Upsert a smart wallet.
        
        Args:
            wallet_id: Wallet address
            smart_score: Calculated smart score
            tier: S/A/B tier
            is_copy_allowed: Whether wallet can be copied
            reason_tags: List of filter failure reasons
            feature_snapshot: Snapshot of features at scoring time
            score_breakdown: Score breakdown by dimension
        """
        with get_session() as session:
            data = {
                "wallet_id": wallet_id,
                "smart_score": smart_score,
                "tier": tier,
                "is_copy_allowed": is_copy_allowed,
                "reason_tags": reason_tags,
                "feature_snapshot": feature_snapshot,
                "score_breakdown": score_breakdown,
                "updated_at": utc_now(),
            }
            
            stmt = insert(SmartWallet).values(**data).on_conflict_do_update(
                index_elements=["wallet_id"],
                set_={
                    k: v for k, v in data.items()
                    if k not in ("wallet_id", "created_at")
                }
            )
            session.execute(stmt)
            session.commit()
    
    def upsert_smart_wallets_batch(
        self,
        wallets: list[dict[str, Any]],
    ) -> int:
        """
        Upsert multiple smart wallets.
        
        Args:
            wallets: List of smart wallet dicts
        
        Returns:
            Number of wallets upserted
        """
        if not wallets:
            return 0
        
        with get_session() as session:
            for wallet in wallets:
                wallet["updated_at"] = utc_now()
                
                stmt = insert(SmartWallet).values(**wallet).on_conflict_do_update(
                    index_elements=["wallet_id"],
                    set_={
                        k: v for k, v in wallet.items()
                        if k not in ("wallet_id", "created_at")
                    }
                )
                session.execute(stmt)
            
            session.commit()
            
            logger.info(
                "smart_wallets_upserted",
                count=len(wallets),
            )
            
            return len(wallets)
    
    def get_smart_wallet(self, wallet_id: str) -> Optional[SmartWallet]:
        """Get smart wallet by ID."""
        with get_session() as session:
            return session.query(SmartWallet).filter(
                SmartWallet.wallet_id == wallet_id
            ).first()
    
    def get_smart_wallets(
        self,
        tier: Optional[str] = None,
        copy_allowed_only: bool = False,
        limit: int = 1000,
    ) -> list[SmartWallet]:
        """
        Get smart wallets.
        
        Args:
            tier: Filter by tier (S/A/B)
            copy_allowed_only: Only return copy-allowed wallets
            limit: Max results
        
        Returns:
            List of SmartWallet objects
        """
        with get_session() as session:
            query = session.query(SmartWallet)
            
            if tier:
                query = query.filter(SmartWallet.tier == tier)
            
            if copy_allowed_only:
                query = query.filter(SmartWallet.is_copy_allowed == True)
            
            return query.order_by(
                SmartWallet.smart_score.desc()
            ).limit(limit).all()
    
    def get_copyable_wallet_ids(self, limit: int = 500) -> list[str]:
        """Get IDs of wallets that can be copied."""
        with get_session() as session:
            wallets = session.query(SmartWallet.wallet_id).filter(
                SmartWallet.is_copy_allowed == True
            ).order_by(
                SmartWallet.smart_score.desc()
            ).limit(limit).all()
            
            return [w.wallet_id for w in wallets]
    
    def get_wallet_ids_by_tier(
        self,
        tiers: list[str],
        copy_allowed_only: bool = True,
    ) -> list[str]:
        """Get wallet IDs for specific tiers."""
        with get_session() as session:
            query = session.query(SmartWallet.wallet_id).filter(
                SmartWallet.tier.in_(tiers)
            )
            
            if copy_allowed_only:
                query = query.filter(SmartWallet.is_copy_allowed == True)
            
            wallets = query.order_by(
                SmartWallet.smart_score.desc()
            ).all()
            
            return [w.wallet_id for w in wallets]
    
    def count_smart_wallets(
        self,
        tier: Optional[str] = None,
        copy_allowed_only: bool = False,
    ) -> int:
        """Count smart wallets."""
        with get_session() as session:
            query = session.query(SmartWallet)
            
            if tier:
                query = query.filter(SmartWallet.tier == tier)
            
            if copy_allowed_only:
                query = query.filter(SmartWallet.is_copy_allowed == True)
            
            return query.count()
    
    def get_tier_distribution(self) -> dict[str, int]:
        """Get distribution of wallets by tier."""
        with get_session() as session:
            result = session.execute(text("""
                SELECT tier, COUNT(*) as count
                FROM smart_wallets
                WHERE tier IS NOT NULL
                GROUP BY tier
            """)).fetchall()
            
            return {row.tier: row.count for row in result}
    
    def get_all_scores(self) -> list[Decimal]:
        """Get all smart scores for percentile calculation."""
        with get_session() as session:
            wallets = session.query(SmartWallet.smart_score).filter(
                SmartWallet.smart_score > 0
            ).all()
            
            return [w.smart_score for w in wallets]
