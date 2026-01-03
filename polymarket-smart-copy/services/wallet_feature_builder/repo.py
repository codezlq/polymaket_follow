"""
Wallet Feature Builder Repository - Database operations.
"""

from datetime import datetime, date
from decimal import Decimal
from typing import Any, Optional

from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert

from libs.db import get_session
from libs.logging import get_logger
from libs.models import WalletFeaturesDaily, WalletRoundTrip
from libs.time_utils import utc_now

logger = get_logger(__name__)


class WalletFeatureRepo:
    """Repository for wallet feature operations."""
    
    def upsert_features(
        self,
        wallet_id: str,
        as_of_date: date,
        features: dict[str, Any],
    ) -> None:
        """
        Upsert wallet features for a date.
        
        Args:
            wallet_id: Wallet address
            as_of_date: Date of features
            features: Feature dict
        """
        with get_session() as session:
            data = {
                "wallet_id": wallet_id,
                "as_of_date": as_of_date,
                **features,
                "updated_at": utc_now(),
            }
            
            stmt = insert(WalletFeaturesDaily).values(**data).on_conflict_do_update(
                index_elements=["wallet_id", "as_of_date"],
                set_={
                    k: v for k, v in data.items()
                    if k not in ("wallet_id", "as_of_date", "created_at")
                }
            )
            session.execute(stmt)
            session.commit()
    
    def upsert_features_batch(
        self,
        feature_records: list[dict[str, Any]],
    ) -> int:
        """
        Upsert multiple wallet features.
        
        Args:
            feature_records: List of feature dicts
        
        Returns:
            Number of records upserted
        """
        if not feature_records:
            return 0
        
        with get_session() as session:
            for record in feature_records:
                record["updated_at"] = utc_now()
                
                stmt = insert(WalletFeaturesDaily).values(**record).on_conflict_do_update(
                    index_elements=["wallet_id", "as_of_date"],
                    set_={
                        k: v for k, v in record.items()
                        if k not in ("wallet_id", "as_of_date", "created_at")
                    }
                )
                session.execute(stmt)
            
            session.commit()
            
            logger.info(
                "wallet_features_upserted",
                count=len(feature_records),
            )
            
            return len(feature_records)
    
    def get_features(
        self,
        wallet_id: str,
        as_of_date: Optional[date] = None,
    ) -> Optional[WalletFeaturesDaily]:
        """
        Get wallet features.
        
        Args:
            wallet_id: Wallet address
            as_of_date: Date (defaults to today)
        
        Returns:
            WalletFeaturesDaily or None
        """
        if as_of_date is None:
            as_of_date = utc_now().date()
        
        with get_session() as session:
            return session.query(WalletFeaturesDaily).filter(
                WalletFeaturesDaily.wallet_id == wallet_id,
                WalletFeaturesDaily.as_of_date == as_of_date,
            ).first()
    
    def get_latest_features(
        self,
        wallet_id: str,
    ) -> Optional[WalletFeaturesDaily]:
        """Get most recent features for a wallet."""
        with get_session() as session:
            return session.query(WalletFeaturesDaily).filter(
                WalletFeaturesDaily.wallet_id == wallet_id,
            ).order_by(
                WalletFeaturesDaily.as_of_date.desc()
            ).first()
    
    def get_all_latest_features(
        self,
        as_of_date: Optional[date] = None,
        limit: int = 10000,
    ) -> list[WalletFeaturesDaily]:
        """
        Get latest features for all wallets.
        
        Args:
            as_of_date: Date filter
            limit: Max results
        
        Returns:
            List of WalletFeaturesDaily
        """
        if as_of_date is None:
            as_of_date = utc_now().date()
        
        with get_session() as session:
            return session.query(WalletFeaturesDaily).filter(
                WalletFeaturesDaily.as_of_date == as_of_date,
            ).limit(limit).all()
    
    def get_percentile_values(
        self,
        as_of_date: Optional[date] = None,
    ) -> dict[str, list[float]]:
        """
        Get all values for percentile calculation.
        
        Returns dict with lists of values for each metric.
        """
        if as_of_date is None:
            as_of_date = utc_now().date()
        
        with get_session() as session:
            features = session.query(WalletFeaturesDaily).filter(
                WalletFeaturesDaily.as_of_date == as_of_date,
            ).all()
            
            return {
                "profit_7d": sorted([float(f.profit_7d) for f in features if f.profit_7d]),
                "profit_30d": sorted([float(f.profit_30d) for f in features if f.profit_30d]),
                "total_profit": sorted([float(f.total_profit) for f in features if f.total_profit]),
            }
    
    def save_round_trips(
        self,
        round_trips: list[dict[str, Any]],
    ) -> int:
        """
        Save round trip records.
        
        Args:
            round_trips: List of round trip dicts
        
        Returns:
            Number saved
        """
        if not round_trips:
            return 0
        
        with get_session() as session:
            for rt in round_trips:
                session.add(WalletRoundTrip(**rt))
            
            session.commit()
            return len(round_trips)
    
    def count_features(self, as_of_date: Optional[date] = None) -> int:
        """Count feature records."""
        if as_of_date is None:
            as_of_date = utc_now().date()
        
        with get_session() as session:
            return session.query(WalletFeaturesDaily).filter(
                WalletFeaturesDaily.as_of_date == as_of_date,
            ).count()
