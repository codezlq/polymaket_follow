"""
Hold Metrics Calculator - Calculates holding time statistics.
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from libs.utils import to_decimal, clamp

from services.wallet_feature_builder.calculators.roundtrip_rebuild import RoundTrip


@dataclass
class HoldMetrics:
    """Hold time metrics."""
    median_hold_time_seconds: Decimal = Decimal("0")
    avg_hold_time_seconds: Decimal = Decimal("0")
    min_hold_time_seconds: Decimal = Decimal("0")
    max_hold_time_seconds: Decimal = Decimal("0")
    
    flip_rate: Decimal = Decimal("0")  # Ratio of quick reversals
    flip_count: int = 0
    total_trips: int = 0
    complete_trips: int = 0
    
    hold_score: Decimal = Decimal("0")  # Normalized score


class HoldMetricsCalculator:
    """
    Calculator for hold time metrics.
    """
    
    def __init__(
        self,
        flip_threshold_seconds: int = 60,
        target_hold_seconds: int = 3600,  # 1 hour target for good hold_score
        min_hold_for_filter_seconds: int = 300,  # 5 min minimum for filter
    ):
        """
        Initialize calculator.
        
        Args:
            flip_threshold_seconds: Max seconds to consider a flip
            target_hold_seconds: Target hold time for score=1
            min_hold_for_filter_seconds: Minimum hold time for hard filter
        """
        self.flip_threshold_seconds = flip_threshold_seconds
        self.target_hold_seconds = target_hold_seconds
        self.min_hold_for_filter_seconds = min_hold_for_filter_seconds
    
    def calculate(self, round_trips: list[RoundTrip]) -> HoldMetrics:
        """
        Calculate hold metrics from round trips.
        
        Args:
            round_trips: List of RoundTrip objects
        
        Returns:
            HoldMetrics object
        """
        metrics = HoldMetrics()
        
        if not round_trips:
            return metrics
        
        # Filter to complete trips only
        complete_trips = [rt for rt in round_trips if rt.is_complete]
        
        metrics.total_trips = len(round_trips)
        metrics.complete_trips = len(complete_trips)
        
        if not complete_trips:
            return metrics
        
        # Extract hold times
        hold_times = sorted([float(rt.hold_time_seconds) for rt in complete_trips])
        
        # Basic stats
        n = len(hold_times)
        
        # Median
        if n % 2 == 0:
            median = (hold_times[n//2 - 1] + hold_times[n//2]) / 2
        else:
            median = hold_times[n//2]
        
        metrics.median_hold_time_seconds = to_decimal(median)
        metrics.avg_hold_time_seconds = to_decimal(sum(hold_times) / n)
        metrics.min_hold_time_seconds = to_decimal(min(hold_times))
        metrics.max_hold_time_seconds = to_decimal(max(hold_times))
        
        # Flip rate
        flip_count = sum(1 for rt in complete_trips if rt.is_flip)
        metrics.flip_count = flip_count
        metrics.flip_rate = to_decimal(flip_count / len(complete_trips))
        
        # Hold score
        metrics.hold_score = self._calculate_hold_score(
            metrics.median_hold_time_seconds
        )
        
        return metrics
    
    def _calculate_hold_score(self, median_hold_seconds: Decimal) -> Decimal:
        """
        Calculate normalized hold score.
        
        Score = clamp(median_hold_time / target_hold, 0, 1)
        """
        if median_hold_seconds <= 0:
            return Decimal("0")
        
        score = median_hold_seconds / to_decimal(self.target_hold_seconds)
        return clamp(score, Decimal("0"), Decimal("1"))
    
    def passes_hard_filter(self, metrics: HoldMetrics, max_flip_rate: Decimal = Decimal("0.3")) -> tuple[bool, list[str]]:
        """
        Check if metrics pass hard filter.
        
        Args:
            metrics: HoldMetrics object
            max_flip_rate: Maximum allowed flip rate
        
        Returns:
            Tuple of (passes, list of failure reasons)
        """
        reasons = []
        
        # Check minimum hold time
        if metrics.median_hold_time_seconds < self.min_hold_for_filter_seconds:
            reasons.append(
                f"median_hold_time too low: {metrics.median_hold_time_seconds}s < {self.min_hold_for_filter_seconds}s"
            )
        
        # Check flip rate
        if metrics.flip_rate > max_flip_rate:
            reasons.append(
                f"flip_rate too high: {metrics.flip_rate:.2%} > {max_flip_rate:.2%}"
            )
        
        return len(reasons) == 0, reasons
    
    def calculate_from_trades(
        self,
        trades: list[dict[str, Any]],
        wallet_id: str,
    ) -> HoldMetrics:
        """
        Calculate hold metrics directly from trades.
        
        Convenience method that handles round trip rebuilding.
        
        Args:
            trades: List of trade dicts
            wallet_id: Wallet address
        
        Returns:
            HoldMetrics object
        """
        from services.wallet_feature_builder.calculators.roundtrip_rebuild import RoundTripRebuilder
        
        rebuilder = RoundTripRebuilder(
            flip_threshold_seconds=self.flip_threshold_seconds
        )
        
        round_trips = rebuilder.rebuild(trades, wallet_id)
        return self.calculate(round_trips)
