"""
Market Analyzer Client - External interface for other services.
"""

from typing import Optional

from libs.schemas import MarketDTO
from services.market_analyzer.service import MarketAnalyzerService
from services.market_analyzer.repo import MarketRepo


class MarketAnalyzerClient:
    """
    Client for accessing market analyzer functionality.
    
    Use this client from other services to access market data.
    """
    
    def __init__(self, service: Optional[MarketAnalyzerService] = None):
        """
        Initialize client.
        
        Args:
            service: Optional service instance (creates new if None)
        """
        self._service = service
        self._repo = MarketRepo()
    
    @property
    def service(self) -> MarketAnalyzerService:
        """Lazy-load service."""
        if self._service is None:
            self._service = MarketAnalyzerService()
        return self._service
    
    def get_recent_resolved(
        self,
        n: int = 10,
        lookback_days: int = 90,
    ) -> list[MarketDTO]:
        """
        Get recently resolved markets.
        
        Args:
            n: Number of markets to return
            lookback_days: Days to look back
        
        Returns:
            List of MarketDTO objects
        """
        return self.service.get_recent_resolved(n=n, lookback_days=lookback_days)
    
    def get_hot_active(self, top_k: int = 50) -> list[MarketDTO]:
        """
        Get top active markets by hot score.
        
        Args:
            top_k: Number of top markets
        
        Returns:
            List of MarketDTO objects
        """
        return self.service.get_hot_active(top_k=top_k)
    
    def get_all_resolved(
        self,
        lookback_days: int = 90,
    ) -> list[MarketDTO]:
        """
        Get all resolved markets within lookback period.
        
        Args:
            lookback_days: Days to look back
        
        Returns:
            List of MarketDTO objects
        """
        markets = self._repo.get_all_resolved_markets(
            lookback_days=lookback_days,
            category=self.service.category,
        )
        return [MarketDTO.model_validate(m) for m in markets]
    
    def get_market(self, market_id: str) -> Optional[MarketDTO]:
        """
        Get single market by ID.
        
        Args:
            market_id: Market identifier
        
        Returns:
            MarketDTO or None
        """
        market = self._repo.get_market(market_id)
        if market:
            return MarketDTO.model_validate(market)
        return None
    
    def sync_markets(self) -> dict[str, int]:
        """
        Trigger market sync.
        
        Returns:
            Dict with counts by status
        """
        active_count = self.service.sync_active_markets()
        resolved_count = self.service.sync_resolved_markets()
        
        return {
            "active": active_count,
            "resolved": resolved_count,
            "total": active_count + resolved_count,
        }
