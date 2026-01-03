"""
Smart Wallet Scorer Client - External interface.
"""

from typing import Any, Optional

from services.smart_wallet_scorer.service import SmartWalletScorerService
from services.smart_wallet_scorer.repo import SmartWalletRepo


class SmartWalletScorerClient:
    """
    Client for accessing smart wallet scorer functionality.
    """
    
    def __init__(self, service: Optional[SmartWalletScorerService] = None):
        """
        Initialize client.
        
        Args:
            service: Optional service instance
        """
        self._service = service
        self._repo = SmartWalletRepo()
    
    @property
    def service(self) -> SmartWalletScorerService:
        """Lazy-load service."""
        if self._service is None:
            self._service = SmartWalletScorerService()
        return self._service
    
    def get_copyable_wallet_ids(self, limit: int = 500) -> list[str]:
        """
        Get IDs of wallets that can be copied.
        
        Args:
            limit: Max wallet IDs
        
        Returns:
            List of wallet ID strings
        """
        return self._repo.get_copyable_wallet_ids(limit)
    
    def get_wallet_ids_by_tier(
        self,
        tiers: list[str],
        copy_allowed_only: bool = True,
    ) -> list[str]:
        """
        Get wallet IDs for specific tiers.
        
        Args:
            tiers: List of tiers (S/A/B)
            copy_allowed_only: Only return copyable wallets
        
        Returns:
            List of wallet ID strings
        """
        return self._repo.get_wallet_ids_by_tier(tiers, copy_allowed_only)
    
    def get_smart_wallets(
        self,
        tier: Optional[str] = None,
        copy_allowed_only: bool = True,
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        """
        Get scored smart wallets.
        
        Args:
            tier: Filter by tier
            copy_allowed_only: Only return copyable wallets
            limit: Max results
        
        Returns:
            List of smart wallet dicts
        """
        return self.service.get_smart_wallets(
            tier=tier,
            copy_allowed_only=copy_allowed_only,
            limit=limit,
        )
    
    def get_wallet_score(self, wallet_id: str) -> Optional[dict[str, Any]]:
        """Get score for a specific wallet."""
        return self.service.get_wallet_score(wallet_id)
    
    def score_wallets(self) -> dict[str, Any]:
        """
        Trigger wallet scoring.
        
        Returns:
            Scoring stats
        """
        return self.service.score_all_wallets()
    
    def get_tier_distribution(self) -> dict[str, int]:
        """Get distribution of wallets by tier."""
        return self._repo.get_tier_distribution()
    
    def count_smart_wallets(
        self,
        tier: Optional[str] = None,
        copy_allowed_only: bool = False,
    ) -> int:
        """Count smart wallets."""
        return self._repo.count_smart_wallets(tier, copy_allowed_only)
