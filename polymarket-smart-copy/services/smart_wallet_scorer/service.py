"""
Smart Wallet Scorer Service - Scores and ranks wallets.
"""

from datetime import date
from decimal import Decimal
from typing import Any, Optional

from libs.logging import get_logger, new_trace_id
from libs.time_utils import utc_now
from libs.utils import to_decimal, load_config, get_config_value

from services.wallet_feature_builder.client import WalletFeatureBuilderClient
from services.smart_wallet_scorer.repo import SmartWalletRepo
from services.smart_wallet_scorer.scoring import (
    SmartWalletScorer,
    HardFilterConfig,
    TierConfig,
    ScoringResult,
    calculate_percentile,
)

logger = get_logger(__name__)


class SmartWalletScorerService:
    """
    Service for scoring wallets and building smart wallet library.
    
    Two-stage process:
    1. Hard filter: Eliminate wallets that don't meet minimum criteria
    2. Scoring: Calculate bias-corrected scores and assign tiers
    """
    
    def __init__(self, config: Optional[dict] = None):
        """
        Initialize service.
        
        Args:
            config: Configuration dict
        """
        self.config = config or load_config()
        self.repo = SmartWalletRepo()
        self.feature_client = WalletFeatureBuilderClient()
        
        # Initialize scorer with config
        filter_config = get_config_value(self.config, "filters.hard_filter", {})
        tier_config = get_config_value(self.config, "filters.tiers", {})
        
        self.scorer = SmartWalletScorer(
            filter_config=HardFilterConfig(
                min_markets_30d=filter_config.get("min_markets_30d", 5),
                min_trades_30d=filter_config.get("min_trades_30d", 20),
                min_median_hold_seconds=filter_config.get("min_median_hold_seconds", 300),
                max_flip_rate=to_decimal(filter_config.get("max_flip_rate", 0.3)),
                reject_copytrap_gt=to_decimal(filter_config.get("reject_copytrap_gt", 0)),
                max_top1_concentration=to_decimal(filter_config.get("max_top1_concentration", 0.75)),
            ),
            tier_config=TierConfig(
                s_percentile=tier_config.get("S", 0.90),
                a_percentile=tier_config.get("A", 0.70),
            ),
        )
    
    def score_all_wallets(
        self,
        as_of_date: Optional[date] = None,
    ) -> dict[str, Any]:
        """
        Score all wallets with features.
        
        Args:
            as_of_date: Date of features to use
        
        Returns:
            Stats dict
        """
        new_trace_id()
        
        if as_of_date is None:
            as_of_date = utc_now().date()
        
        logger.info(
            "smart_wallet_scoring_start",
            as_of_date=as_of_date.isoformat(),
        )
        
        # Get all features
        all_features = self.feature_client.get_all_features(as_of_date)
        
        logger.info(
            "features_loaded",
            count=len(all_features),
        )
        
        if not all_features:
            logger.warning("no_features_found")
            return {"total": 0, "passed_filter": 0, "scored": 0}
        
        # Calculate percentile values for bias correction
        profit_7d_values = sorted([float(f.profit_7d) for f in all_features if f.profit_7d > 0])
        profit_30d_values = sorted([float(f.profit_30d) for f in all_features if f.profit_30d > 0])
        total_profit_values = sorted([float(f.total_profit) for f in all_features if f.total_profit > 0])
        
        # First pass: Score all wallets
        scoring_results: list[ScoringResult] = []
        
        for features in all_features:
            # Calculate percentiles for this wallet
            percentiles = {
                "profit_7d_pct": to_decimal(
                    calculate_percentile(float(features.profit_7d), profit_7d_values)
                ),
                "profit_30d_pct": to_decimal(
                    calculate_percentile(float(features.profit_30d), profit_30d_values)
                ),
                "total_profit_pct": to_decimal(
                    calculate_percentile(float(features.total_profit), total_profit_values)
                ),
            }
            
            result = self.scorer.score_wallet(features, percentiles)
            scoring_results.append(result)
        
        # Second pass: Assign tiers based on all scores
        all_scores = [r.smart_score for r in scoring_results if r.is_copy_allowed]
        
        for result in scoring_results:
            if result.is_copy_allowed and all_scores:
                result.tier = self.scorer.assign_tier(result.smart_score, all_scores)
        
        # Save to database
        wallet_records = []
        for result in scoring_results:
            wallet_records.append({
                "wallet_id": result.wallet_id,
                "smart_score": result.smart_score,
                "tier": result.tier,
                "is_copy_allowed": result.is_copy_allowed,
                "reason_tags": result.reason_tags,
                "feature_snapshot": result.raw_features,
                "score_breakdown": result.score_breakdown,
            })
        
        count = self.repo.upsert_smart_wallets_batch(wallet_records)
        
        # Calculate stats
        stats = {
            "total": len(all_features),
            "passed_filter": sum(1 for r in scoring_results if r.is_copy_allowed),
            "scored": count,
            "tier_s": sum(1 for r in scoring_results if r.tier == "S"),
            "tier_a": sum(1 for r in scoring_results if r.tier == "A"),
            "tier_b": sum(1 for r in scoring_results if r.tier == "B"),
            "rejected": sum(1 for r in scoring_results if not r.is_copy_allowed),
        }
        
        logger.info(
            "smart_wallet_scoring_complete",
            **stats,
        )
        
        return stats
    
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
        wallets = self.repo.get_smart_wallets(
            tier=tier,
            copy_allowed_only=copy_allowed_only,
            limit=limit,
        )
        
        return [
            {
                "wallet_id": w.wallet_id,
                "smart_score": float(w.smart_score),
                "tier": w.tier,
                "is_copy_allowed": w.is_copy_allowed,
                "reason_tags": w.reason_tags,
            }
            for w in wallets
        ]
    
    def get_copyable_wallet_ids(self, limit: int = 500) -> list[str]:
        """Get IDs of wallets that can be copied."""
        return self.repo.get_copyable_wallet_ids(limit)
    
    def get_wallet_score(self, wallet_id: str) -> Optional[dict[str, Any]]:
        """Get score for a specific wallet."""
        wallet = self.repo.get_smart_wallet(wallet_id)
        if wallet:
            return {
                "wallet_id": wallet.wallet_id,
                "smart_score": float(wallet.smart_score),
                "tier": wallet.tier,
                "is_copy_allowed": wallet.is_copy_allowed,
                "reason_tags": wallet.reason_tags,
                "score_breakdown": wallet.score_breakdown,
            }
        return None
