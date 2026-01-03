"""
Wallet Feature Builder Client - External interface.
"""

from datetime import date
from typing import Any, Optional

from libs.models import WalletFeaturesDaily
from libs.time_utils import utc_now

from services.wallet_feature_builder.service import WalletFeatureBuilderService
from services.wallet_feature_builder.repo import WalletFeatureRepo


class WalletFeatureBuilderClient:
    """
    Client for accessing wallet feature builder functionality.
    """
    
    def __init__(self, service: Optional[WalletFeatureBuilderService] = None):
        """
        Initialize client.
        
        Args:
            service: Optional service instance
        """
        self._service = service
        self._repo = WalletFeatureRepo()
    
    @property
    def service(self) -> WalletFeatureBuilderService:
        """Lazy-load service."""
        if self._service is None:
            self._service = WalletFeatureBuilderService()
        return self._service
    
    def get_features(
        self,
        wallet_id: str,
        as_of_date: Optional[date] = None,
    ) -> Optional[dict[str, Any]]:
        """
        Get features for a wallet.
        
        Args:
            wallet_id: Wallet address
            as_of_date: Date (defaults to today)
        
        Returns:
            Feature dict or None
        """
        features = self._repo.get_features(wallet_id, as_of_date)
        if features:
            return {
                "wallet_id": features.wallet_id,
                "as_of_date": features.as_of_date,
                "win_rate_30d": float(features.win_rate_30d),
                "profit_7d": float(features.profit_7d),
                "profit_30d": float(features.profit_30d),
                "total_profit": float(features.total_profit),
                "median_hold_time_30d": float(features.median_hold_time_30d),
                "flip_rate_30d": float(features.flip_rate_30d),
                "copytrap_coeff": float(features.copytrap_coeff),
                "scores": {
                    f"score_{i}": float(getattr(features, f"score_{i}"))
                    for i in range(1, 14)
                },
            }
        return None
    
    def get_latest_features(
        self,
        wallet_id: str,
    ) -> Optional[WalletFeaturesDaily]:
        """Get most recent features for a wallet."""
        return self._repo.get_latest_features(wallet_id)
    
    def get_all_features(
        self,
        as_of_date: Optional[date] = None,
        limit: int = 10000,
    ) -> list[WalletFeaturesDaily]:
        """
        Get features for all wallets.
        
        Args:
            as_of_date: Date filter
            limit: Max results
        
        Returns:
            List of WalletFeaturesDaily
        """
        return self._repo.get_all_latest_features(as_of_date, limit)
    
    def build_features(
        self,
        wallet_id: Optional[str] = None,
        as_of_date: Optional[date] = None,
    ) -> dict[str, Any]:
        """
        Build features for one or all wallets.
        
        Args:
            wallet_id: Single wallet (if None, builds for all)
            as_of_date: Date for features
        
        Returns:
            Stats dict
        """
        if wallet_id:
            features = self.service.build_features_for_wallet(wallet_id, as_of_date)
            self._repo.upsert_features(
                wallet_id=wallet_id,
                as_of_date=as_of_date or utc_now().date(),
                features=features,
            )
            return {"processed": 1, "errors": 0}
        else:
            return self.service.build_features_for_all_wallets(as_of_date)
    
    def count_features(self, as_of_date: Optional[date] = None) -> int:
        """Count feature records."""
        return self._repo.count_features(as_of_date)
