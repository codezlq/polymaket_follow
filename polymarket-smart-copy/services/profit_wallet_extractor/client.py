"""
Profit Wallet Extractor Client - External interface for other services.
"""

from datetime import datetime
from decimal import Decimal
from typing import Optional

from libs.models import ProfitWalletPool
from services.profit_wallet_extractor.service import ProfitWalletExtractorService
from services.profit_wallet_extractor.repo import ProfitWalletRepo


class ProfitWalletExtractorClient:
    """
    Client for accessing profit wallet extractor functionality.
    
    Use this client from other services to access profit wallet data.
    """
    
    def __init__(self, service: Optional[ProfitWalletExtractorService] = None):
        """
        Initialize client.
        
        Args:
            service: Optional service instance
        """
        self._service = service
        self._repo = ProfitWalletRepo()
    
    @property
    def service(self) -> ProfitWalletExtractorService:
        """Lazy-load service."""
        if self._service is None:
            self._service = ProfitWalletExtractorService()
        return self._service
    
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
            min_profit: Minimum 30d profit filter
            updated_after: Filter by update time
        
        Returns:
            List of ProfitWalletPool objects
        """
        return self._repo.get_profit_wallet_pool(
            limit=limit,
            min_profit=min_profit,
            updated_after=updated_after,
        )
    
    def get_wallet_ids(self, limit: int = 1000) -> list[str]:
        """
        Get wallet IDs from profit pool.
        
        Args:
            limit: Max wallet IDs
        
        Returns:
            List of wallet ID strings
        """
        return self._repo.get_wallet_ids_from_pool(limit=limit)
    
    def get_wallet_pnls(
        self,
        wallet_id: str,
        lookback_days: Optional[int] = None,
    ) -> list[dict]:
        """
        Get all market PnLs for a wallet.
        
        Args:
            wallet_id: Wallet address
            lookback_days: Optional lookback period
        
        Returns:
            List of PnL records
        """
        pnls = self._repo.get_wallet_pnls(
            wallet_id=wallet_id,
            lookback_days=lookback_days,
        )
        return [
            {
                "market_id": p.market_id,
                "pnl": float(p.pnl),
                "roi": float(p.roi),
                "buy_count": p.buy_count,
                "sell_count": p.sell_count,
                "first_trade_ts": p.first_trade_ts,
                "last_trade_ts": p.last_trade_ts,
            }
            for p in pnls
        ]
    
    def extract_profit_wallets(self) -> dict:
        """
        Trigger profit wallet extraction.
        
        Returns:
            Extraction stats
        """
        return self.service.process_resolved_markets()
    
    def refresh_pool(self) -> int:
        """
        Refresh profit wallet pool.
        
        Returns:
            Number of wallets in pool
        """
        return self._repo.refresh_profit_wallet_pool()
    
    def count_wallets(self) -> int:
        """Get count of wallets in profit pool."""
        return self._repo.count_profit_wallets()
