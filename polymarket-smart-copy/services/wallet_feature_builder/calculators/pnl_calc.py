"""
PnL Calculator - Computes profit/loss metrics for wallets.
"""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any, Optional

from libs.time_utils import days_ago
from libs.utils import to_decimal, safe_divide


@dataclass
class WindowStats:
    """Statistics for a time window."""
    profit: Decimal = Decimal("0")
    buy_count: int = 0
    sell_count: int = 0
    total_buy_cost: Decimal = Decimal("0")
    total_sell_revenue: Decimal = Decimal("0")
    markets_traded: int = 0
    
    # Per-market profits (for concentration analysis)
    market_profits: list[tuple[str, Decimal]] = None  # [(market_id, pnl), ...]
    
    def __post_init__(self):
        if self.market_profits is None:
            self.market_profits = []


class PnlCalculator:
    """
    Calculates PnL metrics for wallets across time windows.
    """
    
    def __init__(self):
        pass
    
    def calculate_window_stats(
        self,
        pnl_records: list[dict[str, Any]],
        window_days: int,
    ) -> WindowStats:
        """
        Calculate stats for a time window.
        
        Args:
            pnl_records: List of wallet_market_pnl records
            window_days: Number of days in window
        
        Returns:
            WindowStats object
        """
        cutoff = days_ago(window_days)
        
        stats = WindowStats()
        market_set = set()
        
        for record in pnl_records:
            # Check if within window
            last_trade_ts = record.get("last_trade_ts")
            if last_trade_ts and last_trade_ts < cutoff:
                continue
            
            market_id = record.get("market_id", "")
            pnl = to_decimal(record.get("pnl", 0))
            
            stats.profit += pnl
            stats.buy_count += int(record.get("buy_count", 0))
            stats.sell_count += int(record.get("sell_count", 0))
            stats.total_buy_cost += to_decimal(record.get("buy_cost", 0))
            stats.total_sell_revenue += to_decimal(record.get("sell_revenue", 0))
            
            market_set.add(market_id)
            stats.market_profits.append((market_id, pnl))
        
        stats.markets_traded = len(market_set)
        
        return stats
    
    def calculate_win_rate(
        self,
        pnl_records: list[dict[str, Any]],
        window_days: int = 30,
    ) -> Decimal:
        """
        Calculate win rate (% of profitable markets).
        
        Args:
            pnl_records: List of wallet_market_pnl records
            window_days: Window in days
        
        Returns:
            Win rate as decimal (0-1)
        """
        cutoff = days_ago(window_days)
        
        wins = 0
        total = 0
        
        for record in pnl_records:
            last_trade_ts = record.get("last_trade_ts")
            if last_trade_ts and last_trade_ts < cutoff:
                continue
            
            pnl = to_decimal(record.get("pnl", 0))
            total += 1
            if pnl > 0:
                wins += 1
        
        if total == 0:
            return Decimal("0")
        
        return to_decimal(wins / total)
    
    def calculate_concentration(
        self,
        market_profits: list[tuple[str, Decimal]],
    ) -> dict[str, Decimal]:
        """
        Calculate profit/loss concentration ratios.
        
        Args:
            market_profits: List of (market_id, pnl) tuples
        
        Returns:
            Dict with concentration ratios
        """
        if not market_profits:
            return {
                "profit_top1_ratio": Decimal("0"),
                "profit_top5_ratio": Decimal("0"),
                "profit_top10_ratio": Decimal("0"),
                "loss_top1_ratio": Decimal("0"),
                "loss_top5_ratio": Decimal("0"),
                "loss_top10_ratio": Decimal("0"),
                "total_profit_pos": Decimal("0"),
                "total_loss": Decimal("0"),
            }
        
        # Separate profits and losses
        profits = sorted(
            [(m, p) for m, p in market_profits if p > 0],
            key=lambda x: x[1],
            reverse=True
        )
        losses = sorted(
            [(m, p) for m, p in market_profits if p < 0],
            key=lambda x: x[1]  # Most negative first
        )
        
        total_profit_pos = sum(p for _, p in profits)
        total_loss = abs(sum(p for _, p in losses))
        
        # Profit concentration
        def calc_ratio(items: list, count: int, total: Decimal) -> Decimal:
            if total == 0 or not items:
                return Decimal("0")
            top_sum = sum(abs(p) for _, p in items[:count])
            return safe_divide(top_sum, total)
        
        return {
            "profit_top1_ratio": calc_ratio(profits, 1, total_profit_pos),
            "profit_top5_ratio": calc_ratio(profits, 5, total_profit_pos),
            "profit_top10_ratio": calc_ratio(profits, 10, total_profit_pos),
            "loss_top1_ratio": calc_ratio(losses, 1, total_loss),
            "loss_top5_ratio": calc_ratio(losses, 5, total_loss),
            "loss_top10_ratio": calc_ratio(losses, 10, total_loss),
            "total_profit_pos": total_profit_pos,
            "total_loss": to_decimal(total_loss),
        }
    
    def calculate_total_profit(
        self,
        market_profits: list[tuple[str, Decimal]],
        top_n: int = 30,
    ) -> Decimal:
        """
        Calculate total profit from top N markets.
        
        Formula: sum(top30_profit_markets) + sum(top30_loss_markets)
        
        Args:
            market_profits: List of (market_id, pnl) tuples
            top_n: Number of top markets to consider
        
        Returns:
            Total profit
        """
        if not market_profits:
            return Decimal("0")
        
        # Sort by absolute value
        profits = sorted(
            [(m, p) for m, p in market_profits if p > 0],
            key=lambda x: x[1],
            reverse=True
        )[:top_n]
        
        losses = sorted(
            [(m, p) for m, p in market_profits if p < 0],
            key=lambda x: x[1]
        )[:top_n]
        
        total = sum(p for _, p in profits) + sum(p for _, p in losses)
        
        return total
    
    def calculate_avg_profit_per_trade(
        self,
        total_profit: Decimal,
        trade_count: int,
    ) -> Decimal:
        """Calculate average profit per trade."""
        if trade_count == 0:
            return Decimal("0")
        return total_profit / to_decimal(trade_count)
    
    def calculate_roi(
        self,
        profit: Decimal,
        cost: Decimal,
    ) -> Decimal:
        """Calculate ROI."""
        return safe_divide(profit, cost)
