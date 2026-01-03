"""
Wallet Feature Builder Service

Calculates wallet features for smart wallet scoring:
- 13-dimension scoring metrics
- Hold time statistics
- Copytrap coefficient detection
"""

from services.wallet_feature_builder.service import WalletFeatureBuilderService
from services.wallet_feature_builder.client import WalletFeatureBuilderClient

__all__ = ["WalletFeatureBuilderService", "WalletFeatureBuilderClient"]
