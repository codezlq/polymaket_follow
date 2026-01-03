"""
13-Dimension Metrics Calculator

Implements the 13-dimension scoring system for smart wallet evaluation.
"""

import math
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Optional

from libs.utils import to_decimal, clamp, linear_score, safe_divide


@dataclass
class Metrics13Result:
    """Result of 13-dimension scoring."""
    
    # Raw metrics
    win_rate_30d: Decimal = Decimal("0")
    profit_7d: Decimal = Decimal("0")
    profit_30d: Decimal = Decimal("0")
    avg_profit_per_buy: Decimal = Decimal("0")
    avg_profit_per_sell: Decimal = Decimal("0")
    total_profit: Decimal = Decimal("0")
    
    # Concentration ratios
    profit_top1_ratio: Decimal = Decimal("0")
    profit_top5_ratio: Decimal = Decimal("0")
    profit_top10_ratio: Decimal = Decimal("0")
    loss_top1_ratio: Decimal = Decimal("0")
    loss_top5_ratio: Decimal = Decimal("0")
    loss_top10_ratio: Decimal = Decimal("0")
    
    # 13 dimension scores
    score_1: Decimal = Decimal("0")  # win_rate
    score_2: Decimal = Decimal("0")  # profit_7d
    score_3: Decimal = Decimal("0")  # profit_30d
    score_4: Decimal = Decimal("0")  # avg_profit_buy
    score_5: Decimal = Decimal("0")  # avg_profit_sell
    score_6: Decimal = Decimal("0")  # style
    score_7: Decimal = Decimal("0")  # total_profit
    score_8: Decimal = Decimal("0")  # top1 concentration
    score_9: Decimal = Decimal("0")  # top5 concentration
    score_10: Decimal = Decimal("0") # top10 concentration
    score_11: Decimal = Decimal("0") # loss_top1
    score_12: Decimal = Decimal("0") # loss_top5
    score_13: Decimal = Decimal("0") # loss_top10
    
    # Bias correction values
    score_2_log_fix: Decimal = Decimal("0")
    score_2_pct_fix: Decimal = Decimal("0")
    score_3_log_fix: Decimal = Decimal("0")
    score_3_pct_fix: Decimal = Decimal("0")
    score_7_log_fix: Decimal = Decimal("0")
    score_7_pct_fix: Decimal = Decimal("0")
    
    # Penalty factors
    buy_count_penalty: Decimal = Decimal("1")
    sell_count_penalty: Decimal = Decimal("1")
    
    def total_score(self) -> Decimal:
        """Calculate total score from all dimensions."""
        return (
            self.score_1 + self.score_2 + self.score_3 +
            self.score_4 + self.score_5 + self.score_6 +
            self.score_7 + self.score_8 + self.score_9 +
            self.score_10 + self.score_11 + self.score_12 +
            self.score_13
        )


class Metrics13Calculator:
    """
    Calculator for 13-dimension smart wallet metrics.
    
    All thresholds and parameters are configurable.
    """
    
    def __init__(
        self,
        # Profit thresholds
        profit_7d_threshold: Decimal = Decimal("50000"),
        profit_30d_threshold: Decimal = Decimal("100000"),
        
        # Avg profit thresholds
        avg_profit_low: Decimal = Decimal("300"),
        avg_profit_high: Decimal = Decimal("2000"),
        roi_threshold: Decimal = Decimal("0.3"),
        
        # Trade count for penalty
        min_trade_count: int = 5,
        
        # Total profit thresholds
        total_profit_low: Decimal = Decimal("10000"),
        total_profit_high: Decimal = Decimal("100000"),
        
        # Concentration thresholds
        top1_profit_ratio_max: Decimal = Decimal("0.75"),
        top5_profit_ratio_max: Decimal = Decimal("1.00"),
        top10_profit_ratio_max: Decimal = Decimal("1.50"),
        
        # Style threshold
        style_ratio_threshold: Decimal = Decimal("1.5"),
    ):
        self.profit_7d_threshold = profit_7d_threshold
        self.profit_30d_threshold = profit_30d_threshold
        self.avg_profit_low = avg_profit_low
        self.avg_profit_high = avg_profit_high
        self.roi_threshold = roi_threshold
        self.min_trade_count = min_trade_count
        self.total_profit_low = total_profit_low
        self.total_profit_high = total_profit_high
        self.top1_profit_ratio_max = top1_profit_ratio_max
        self.top5_profit_ratio_max = top5_profit_ratio_max
        self.top10_profit_ratio_max = top10_profit_ratio_max
        self.style_ratio_threshold = style_ratio_threshold
    
    def calculate(
        self,
        win_rate_30d: Decimal,
        profit_7d: Decimal,
        profit_30d: Decimal,
        buy_count_30d: int,
        sell_count_30d: int,
        total_buy_cost_30d: Decimal,
        total_sell_revenue_30d: Decimal,
        total_profit: Decimal,
        total_profit_pos: Decimal,
        total_loss: Decimal,
        profit_top1_ratio: Decimal,
        profit_top5_ratio: Decimal,
        profit_top10_ratio: Decimal,
        loss_top1_ratio: Decimal,
        loss_top5_ratio: Decimal,
        loss_top10_ratio: Decimal,
        # Percentile values (for bias correction)
        profit_7d_percentile: Optional[Decimal] = None,
        profit_30d_percentile: Optional[Decimal] = None,
        total_profit_percentile: Optional[Decimal] = None,
    ) -> Metrics13Result:
        """
        Calculate all 13 dimension scores.
        
        Args:
            All input metrics and percentile values
        
        Returns:
            Metrics13Result with all scores
        """
        result = Metrics13Result()
        
        # Store raw values
        result.win_rate_30d = win_rate_30d
        result.profit_7d = profit_7d
        result.profit_30d = profit_30d
        result.total_profit = total_profit
        result.profit_top1_ratio = profit_top1_ratio
        result.profit_top5_ratio = profit_top5_ratio
        result.profit_top10_ratio = profit_top10_ratio
        result.loss_top1_ratio = loss_top1_ratio
        result.loss_top5_ratio = loss_top5_ratio
        result.loss_top10_ratio = loss_top10_ratio
        
        # Calculate avg profit per trade
        result.avg_profit_per_buy = safe_divide(profit_30d, to_decimal(max(buy_count_30d, 1)))
        result.avg_profit_per_sell = safe_divide(profit_30d, to_decimal(max(sell_count_30d, 1)))
        
        # Calculate penalties
        result.buy_count_penalty = clamp(
            to_decimal(buy_count_30d) / to_decimal(self.min_trade_count),
            Decimal("0"),
            Decimal("1")
        )
        result.sell_count_penalty = clamp(
            to_decimal(sell_count_30d) / to_decimal(self.min_trade_count),
            Decimal("0"),
            Decimal("1")
        )
        
        # Score 1: Win Rate (max 1.0)
        result.score_1 = clamp(win_rate_30d, Decimal("0"), Decimal("1"))
        
        # Score 2: 7-day Profit (max 1.0)
        result.score_2, result.score_2_log_fix, result.score_2_pct_fix = \
            self._calc_profit_score(
                profit_7d,
                self.profit_7d_threshold,
                profit_7d_percentile,
            )
        
        # Score 3: 30-day Profit (max 1.0)
        result.score_3, result.score_3_log_fix, result.score_3_pct_fix = \
            self._calc_profit_score(
                profit_30d,
                self.profit_30d_threshold,
                profit_30d_percentile,
            )
        
        # Score 4: Avg Profit per Buy (max 1.0)
        result.score_4 = self._calc_avg_profit_score(
            result.avg_profit_per_buy,
            profit_30d,
            total_buy_cost_30d,
            result.buy_count_penalty,
        )
        
        # Score 5: Avg Profit per Sell (max 1.0)
        result.score_5 = self._calc_avg_profit_score(
            result.avg_profit_per_sell,
            profit_30d,
            total_sell_revenue_30d,
            result.sell_count_penalty,
        )
        
        # Score 6: Style (max 1.0)
        result.score_6 = self._calc_style_score(
            result.avg_profit_per_buy,
            result.avg_profit_per_sell,
            result.score_5,
            result.buy_count_penalty,
            result.sell_count_penalty,
        )
        
        # Score 7: Total Profit (max 1.0)
        result.score_7, result.score_7_log_fix, result.score_7_pct_fix = \
            self._calc_total_profit_score(
                total_profit,
                total_profit_percentile,
            )
        
        # Scores 8-10: Profit Concentration (max 0.166 each)
        concentration_base = result.score_7 / Decimal("6")
        
        result.score_8 = self._calc_concentration_score(
            profit_top1_ratio,
            self.top1_profit_ratio_max,
            concentration_base,
        )
        result.score_9 = self._calc_concentration_score(
            profit_top5_ratio,
            self.top5_profit_ratio_max,
            concentration_base,
        )
        result.score_10 = self._calc_concentration_score(
            profit_top10_ratio,
            self.top10_profit_ratio_max,
            concentration_base,
        )
        
        # Scores 11-13: Loss Concentration (max 0.166 each)
        result.score_11 = self._calc_concentration_score(
            loss_top1_ratio,
            self.top1_profit_ratio_max,
            concentration_base,
        )
        result.score_12 = self._calc_concentration_score(
            loss_top5_ratio,
            self.top5_profit_ratio_max,
            concentration_base,
        )
        result.score_13 = self._calc_concentration_score(
            loss_top10_ratio,
            self.top10_profit_ratio_max,
            concentration_base,
        )
        
        return result
    
    def _calc_profit_score(
        self,
        profit: Decimal,
        threshold: Decimal,
        percentile: Optional[Decimal],
    ) -> tuple[Decimal, Decimal, Decimal]:
        """
        Calculate profit score with bias correction.
        
        Returns: (final_score, log_fix, pct_fix)
        """
        # Raw linear score
        if profit <= 0:
            raw = Decimal("0")
        else:
            raw = clamp(profit / threshold, Decimal("0"), Decimal("1"))
        
        # Log fix
        if profit <= 0:
            log_fix = Decimal("0")
        else:
            log_val = math.log(float(profit) + 1) / math.log(float(threshold) + 1)
            log_fix = clamp(to_decimal(log_val), Decimal("0"), Decimal("1"))
        
        # Percentile fix
        pct_fix = percentile if percentile is not None else Decimal("0")
        
        # Final score: 50% raw + 50% max(log_fix, pct_fix)
        bias_fix = max(log_fix, pct_fix)
        final_score = Decimal("0.5") * raw + Decimal("0.5") * bias_fix
        
        return final_score, log_fix, pct_fix
    
    def _calc_avg_profit_score(
        self,
        avg_profit: Decimal,
        total_profit: Decimal,
        total_cost: Decimal,
        count_penalty: Decimal,
    ) -> Decimal:
        """
        Calculate avg profit per trade score with ROI fix and penalty.
        """
        # Raw linear score
        raw = linear_score(avg_profit, self.avg_profit_low, self.avg_profit_high)
        
        # ROI fix
        roi = safe_divide(total_profit, total_cost)
        roi_fix = linear_score(roi, Decimal("0"), self.roi_threshold)
        
        # Final score with penalty
        return count_penalty * max(raw, roi_fix)
    
    def _calc_style_score(
        self,
        avg_profit_buy: Decimal,
        avg_profit_sell: Decimal,
        score_5: Decimal,
        buy_penalty: Decimal,
        sell_penalty: Decimal,
    ) -> Decimal:
        """
        Calculate style score.
        
        Style ratio = avg_profit_buy / avg_profit_sell
        Only scores if ratio > 1.5
        """
        if avg_profit_sell <= 0:
            return Decimal("0")
        
        style_ratio = avg_profit_buy / avg_profit_sell
        
        if style_ratio <= self.style_ratio_threshold:
            return Decimal("0")
        
        # Score is 50% of sell score, with penalty
        min_penalty = min(buy_penalty, sell_penalty)
        return Decimal("0.5") * score_5 * min_penalty
    
    def _calc_total_profit_score(
        self,
        total_profit: Decimal,
        percentile: Optional[Decimal],
    ) -> tuple[Decimal, Decimal, Decimal]:
        """
        Calculate total profit score with bias correction.
        """
        # Raw linear score
        raw = linear_score(total_profit, self.total_profit_low, self.total_profit_high)
        
        # Log fix
        if total_profit <= 0:
            log_fix = Decimal("0")
        else:
            log_val = math.log(float(total_profit) + 1) / math.log(float(self.total_profit_high) + 1)
            log_fix = clamp(to_decimal(log_val), Decimal("0"), Decimal("1"))
        
        # Percentile fix
        pct_fix = percentile if percentile is not None else Decimal("0")
        
        # Final score
        bias_fix = max(log_fix, pct_fix)
        final_score = Decimal("0.5") * raw + Decimal("0.5") * bias_fix
        
        return final_score, log_fix, pct_fix
    
    def _calc_concentration_score(
        self,
        ratio: Decimal,
        threshold: Decimal,
        base_score: Decimal,
    ) -> Decimal:
        """
        Calculate concentration score.
        
        Scores if ratio is below threshold (diversified).
        """
        if ratio <= 0 or ratio >= threshold:
            return Decimal("0")
        
        return base_score
