"""
Smart Wallet Scoring Logic

Implements:
- Hard filtering (Stage 0)
- Bias-corrected scoring (Stage 1)
- Tier assignment
"""

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Optional

from libs.utils import to_decimal, clamp
from libs.models import WalletFeaturesDaily


@dataclass
class HardFilterConfig:
    """Configuration for hard filters."""
    min_markets_30d: int = 5
    min_trades_30d: int = 20
    min_median_hold_seconds: int = 300  # 5 minutes
    max_flip_rate: Decimal = Decimal("0.3")
    reject_copytrap_gt: Decimal = Decimal("0")
    max_top1_concentration: Decimal = Decimal("0.75")


@dataclass
class TierConfig:
    """Configuration for tier thresholds."""
    s_percentile: float = 0.90  # Top 10%
    a_percentile: float = 0.70  # Top 30%


@dataclass
class HardFilterResult:
    """Result of hard filter check."""
    passed: bool
    reasons: list[str] = field(default_factory=list)
    
    def add_failure(self, reason: str) -> None:
        self.passed = False
        self.reasons.append(reason)


@dataclass
class ScoringResult:
    """Result of scoring."""
    wallet_id: str
    smart_score: Decimal
    tier: Optional[str]  # S/A/B
    is_copy_allowed: bool
    reason_tags: list[str]
    score_breakdown: dict[str, Decimal]
    raw_features: dict[str, Any]


class SmartWalletScorer:
    """
    Scorer for smart wallet evaluation.
    
    Two-stage process:
    1. Hard filter: Binary pass/fail based on minimum requirements
    2. Scoring: Bias-corrected scoring with tier assignment
    """
    
    def __init__(
        self,
        filter_config: Optional[HardFilterConfig] = None,
        tier_config: Optional[TierConfig] = None,
    ):
        """
        Initialize scorer.
        
        Args:
            filter_config: Hard filter configuration
            tier_config: Tier threshold configuration
        """
        self.filter_config = filter_config or HardFilterConfig()
        self.tier_config = tier_config or TierConfig()
    
    def hard_filter(
        self,
        features: WalletFeaturesDaily,
    ) -> HardFilterResult:
        """
        Apply hard filters to wallet features.
        
        Args:
            features: Wallet features
        
        Returns:
            HardFilterResult with pass/fail and reasons
        """
        result = HardFilterResult(passed=True)
        cfg = self.filter_config
        
        # Check minimum markets traded
        if features.markets_traded_30d < cfg.min_markets_30d:
            result.add_failure(
                f"markets_traded_30d too low: {features.markets_traded_30d} < {cfg.min_markets_30d}"
            )
        
        # Check minimum trades
        total_trades = features.buy_count_30d + features.sell_count_30d
        if total_trades < cfg.min_trades_30d:
            result.add_failure(
                f"total_trades_30d too low: {total_trades} < {cfg.min_trades_30d}"
            )
        
        # Check median hold time
        if features.median_hold_time_30d < cfg.min_median_hold_seconds:
            result.add_failure(
                f"median_hold_time too low: {features.median_hold_time_30d}s < {cfg.min_median_hold_seconds}s"
            )
        
        # Check flip rate
        if features.flip_rate_30d > cfg.max_flip_rate:
            result.add_failure(
                f"flip_rate too high: {features.flip_rate_30d:.2%} > {cfg.max_flip_rate:.2%}"
            )
        
        # Check copytrap coefficient (STRICT: any copytrap > 0 fails)
        if features.copytrap_coeff > cfg.reject_copytrap_gt:
            result.add_failure(
                f"copytrap_coeff > 0: {features.copytrap_coeff:.4f}"
            )
        
        # Check concentration (single market dominance)
        if features.profit_top1_ratio > cfg.max_top1_concentration:
            result.add_failure(
                f"profit_top1_ratio too high: {features.profit_top1_ratio:.2%} > {cfg.max_top1_concentration:.2%}"
            )
        
        return result
    
    def calculate_score(
        self,
        features: WalletFeaturesDaily,
        percentiles: Optional[dict[str, Decimal]] = None,
    ) -> dict[str, Any]:
        """
        Calculate bias-corrected smart score.
        
        Args:
            features: Wallet features with 13-dimension scores
            percentiles: Optional percentile values for this wallet
        
        Returns:
            Dict with score and breakdown
        """
        # Get base scores from features
        base_scores = {
            f"score_{i}": to_decimal(getattr(features, f"score_{i}", 0))
            for i in range(1, 14)
        }
        
        # Apply bias correction for money-amount metrics
        corrected_scores = base_scores.copy()
        
        # Score 2: 7-day profit - use log/percentile fix
        if percentiles:
            log_fix = to_decimal(features.score_2_log_fix)
            pct_fix = percentiles.get("profit_7d_pct", Decimal("0"))
            bias_fix = max(log_fix, pct_fix)
            raw_2 = base_scores["score_2"]
            corrected_scores["score_2"] = Decimal("0.5") * raw_2 + Decimal("0.5") * bias_fix
        
        # Score 3: 30-day profit
        if percentiles:
            log_fix = to_decimal(features.score_3_log_fix)
            pct_fix = percentiles.get("profit_30d_pct", Decimal("0"))
            bias_fix = max(log_fix, pct_fix)
            raw_3 = base_scores["score_3"]
            corrected_scores["score_3"] = Decimal("0.5") * raw_3 + Decimal("0.5") * bias_fix
        
        # Score 7: Total profit
        if percentiles:
            log_fix = to_decimal(features.score_7_log_fix)
            pct_fix = percentiles.get("total_profit_pct", Decimal("0"))
            bias_fix = max(log_fix, pct_fix)
            raw_7 = base_scores["score_7"]
            corrected_scores["score_7"] = Decimal("0.5") * raw_7 + Decimal("0.5") * bias_fix
        
        # Add hold score as bonus (small weight)
        hold_bonus = to_decimal(features.hold_score) * Decimal("0.1")
        
        # Calculate total score
        total_score = sum(corrected_scores.values()) + hold_bonus
        
        # Normalize to 0-10 scale
        max_possible = Decimal("10")  # Theoretical max with all dimensions
        normalized_score = clamp(total_score / max_possible * Decimal("10"), Decimal("0"), Decimal("10"))
        
        return {
            "smart_score": normalized_score,
            "total_raw": sum(base_scores.values()),
            "total_corrected": total_score,
            "hold_bonus": hold_bonus,
            "score_breakdown": corrected_scores,
        }
    
    def assign_tier(
        self,
        score: Decimal,
        all_scores: list[Decimal],
    ) -> str:
        """
        Assign tier based on score percentile.
        
        Args:
            score: Wallet's smart score
            all_scores: All wallet scores for percentile calculation
        
        Returns:
            Tier string (S/A/B)
        """
        if not all_scores:
            return "B"
        
        sorted_scores = sorted(all_scores)
        n = len(sorted_scores)
        
        # Find percentile
        position = sum(1 for s in sorted_scores if s <= score)
        percentile = position / n
        
        if percentile >= self.tier_config.s_percentile:
            return "S"
        elif percentile >= self.tier_config.a_percentile:
            return "A"
        else:
            return "B"
    
    def score_wallet(
        self,
        features: WalletFeaturesDaily,
        percentiles: Optional[dict[str, Decimal]] = None,
        all_scores: Optional[list[Decimal]] = None,
    ) -> ScoringResult:
        """
        Complete scoring pipeline for a wallet.
        
        Args:
            features: Wallet features
            percentiles: Optional percentile values
            all_scores: Optional all scores for tier assignment
        
        Returns:
            ScoringResult with score, tier, and reasons
        """
        # Stage 0: Hard filter
        filter_result = self.hard_filter(features)
        
        # Stage 1: Score calculation
        score_result = self.calculate_score(features, percentiles)
        smart_score = score_result["smart_score"]
        
        # Tier assignment
        tier = None
        if filter_result.passed:
            if all_scores:
                tier = self.assign_tier(smart_score, all_scores)
            else:
                # Default tier based on absolute score
                if smart_score >= Decimal("7"):
                    tier = "S"
                elif smart_score >= Decimal("5"):
                    tier = "A"
                else:
                    tier = "B"
        
        # Determine copy allowed
        is_copy_allowed = filter_result.passed and features.copytrap_coeff == 0
        
        # Build raw features dict
        raw_features = {
            "win_rate_30d": float(features.win_rate_30d),
            "profit_30d": float(features.profit_30d),
            "markets_traded_30d": features.markets_traded_30d,
            "median_hold_time_30d": float(features.median_hold_time_30d),
            "flip_rate_30d": float(features.flip_rate_30d),
            "copytrap_coeff": float(features.copytrap_coeff),
        }
        
        return ScoringResult(
            wallet_id=features.wallet_id,
            smart_score=smart_score,
            tier=tier,
            is_copy_allowed=is_copy_allowed,
            reason_tags=filter_result.reasons,
            score_breakdown={k: float(v) for k, v in score_result["score_breakdown"].items()},
            raw_features=raw_features,
        )


def calculate_percentile(value: float, sorted_values: list[float]) -> float:
    """Calculate percentile of value in sorted list."""
    if not sorted_values:
        return 0.0
    position = sum(1 for v in sorted_values if v <= value)
    return position / len(sorted_values)


def winsorize(values: list[float], lower: float = 0.05, upper: float = 0.95) -> list[float]:
    """Winsorize values to specified percentiles."""
    if not values:
        return values
    
    sorted_v = sorted(values)
    n = len(sorted_v)
    
    lower_idx = max(0, int(n * lower))
    upper_idx = min(n - 1, int(n * upper))
    
    lower_bound = sorted_v[lower_idx]
    upper_bound = sorted_v[upper_idx]
    
    return [max(lower_bound, min(upper_bound, v)) for v in values]
