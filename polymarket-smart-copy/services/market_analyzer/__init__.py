"""
Market Analyzer Service

Fetches and analyzes markets from Gamma API:
- Categories: CRYPTO markets
- Status: active and resolved
- Calculates hot_score for ranking
"""

from services.market_analyzer.service import MarketAnalyzerService
from services.market_analyzer.client import MarketAnalyzerClient

__all__ = ["MarketAnalyzerService", "MarketAnalyzerClient"]
