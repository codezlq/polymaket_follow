"""
Smart Wallet Scorer Service

Scores wallets to determine smart wallet library:
- Hard filtering (min trades, hold time, copytrap)
- Bias-corrected scoring (winsorize, log, percentile)
- Tier assignment (S/A/B)
"""

from services.smart_wallet_scorer.service import SmartWalletScorerService
from services.smart_wallet_scorer.client import SmartWalletScorerClient

__all__ = ["SmartWalletScorerService", "SmartWalletScorerClient"]
