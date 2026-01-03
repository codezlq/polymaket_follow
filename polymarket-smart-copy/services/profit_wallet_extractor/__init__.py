"""
Profit Wallet Extractor Service

Extracts profitable wallets from resolved markets:
- Calculates wallet PnL per market
- Builds profit wallet pool
- Supports incremental updates with cursor
"""

from services.profit_wallet_extractor.service import ProfitWalletExtractorService
from services.profit_wallet_extractor.client import ProfitWalletExtractorClient

__all__ = ["ProfitWalletExtractorService", "ProfitWalletExtractorClient"]
