"""
Copytrap Detector - Detects potential copy trade traps.

Copytrap patterns:
- Small amount trades (near min_copy_amount)
- Low liquidity markets
- Quick buy-sell pairs (within 60s)
- Same size for buy and sell (±5%)
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Optional

from libs.time_utils import parse_ts
from libs.utils import to_decimal


@dataclass
class CopytrapEvent:
    """A detected copytrap event."""
    wallet_id: str
    market_id: str
    buy_trade: dict[str, Any]
    sell_trade: dict[str, Any]
    time_diff_seconds: float
    size_diff_pct: float
    is_low_liquidity: bool
    is_small_amount: bool


@dataclass
class CopytrapResult:
    """Result of copytrap detection."""
    wallet_id: str
    copytrap_coeff: Decimal  # Ratio of copytrap events to total events
    copytrap_count: int
    total_events: int
    events: list[CopytrapEvent]
    
    def is_copytrap_wallet(self) -> bool:
        """Check if wallet shows copytrap behavior."""
        return self.copytrap_coeff > 0


class CopytrapDetector:
    """
    Detector for copy trade trap patterns.
    
    A wallet is flagged as potential copytrap if it shows patterns of:
    - Small trades designed to trigger copy signals
    - Quick reversals to exit before copiers
    - Trading in low liquidity markets
    """
    
    def __init__(
        self,
        sample_size: int = 50,
        time_window_seconds: int = 60,
        size_tolerance_pct: float = 0.05,  # ±5%
        small_amount_threshold: Decimal = Decimal("50"),
        min_liquidity_threshold: Decimal = Decimal("1000"),
    ):
        """
        Initialize detector.
        
        Args:
            sample_size: Number of recent trades to analyze
            time_window_seconds: Max time between buy and sell for copytrap
            size_tolerance_pct: Size difference tolerance for matching
            small_amount_threshold: Threshold for "small" trades
            min_liquidity_threshold: Threshold for "low" liquidity
        """
        self.sample_size = sample_size
        self.time_window_seconds = time_window_seconds
        self.size_tolerance_pct = size_tolerance_pct
        self.small_amount_threshold = small_amount_threshold
        self.min_liquidity_threshold = min_liquidity_threshold
    
    def detect(
        self,
        trades: list[dict[str, Any]],
        wallet_id: str,
        market_liquidity: Optional[dict[str, Decimal]] = None,
    ) -> CopytrapResult:
        """
        Detect copytrap patterns in trades.
        
        Args:
            trades: List of trade dicts
            wallet_id: Wallet address
            market_liquidity: Optional dict of market_id -> liquidity
        
        Returns:
            CopytrapResult object
        """
        if not trades:
            return CopytrapResult(
                wallet_id=wallet_id,
                copytrap_coeff=Decimal("0"),
                copytrap_count=0,
                total_events=0,
                events=[],
            )
        
        # Sort by time and limit to sample size
        sorted_trades = sorted(
            trades,
            key=lambda t: parse_ts(t.get("timestamp") or t.get("ts") or t.get("createdAt")) or datetime.min,
            reverse=True
        )[:self.sample_size]
        
        market_liquidity = market_liquidity or {}
        copytrap_events = []
        
        # Group by market
        by_market: dict[str, list[dict]] = {}
        for trade in sorted_trades:
            market_id = str(trade.get("market_id") or trade.get("market") or trade.get("conditionId"))
            if market_id not in by_market:
                by_market[market_id] = []
            by_market[market_id].append(trade)
        
        # Detect patterns in each market
        for market_id, market_trades in by_market.items():
            events = self._detect_in_market(
                trades=market_trades,
                wallet_id=wallet_id,
                market_id=market_id,
                liquidity=market_liquidity.get(market_id, Decimal("0")),
            )
            copytrap_events.extend(events)
        
        # Calculate coefficient
        total_events = len(sorted_trades)
        copytrap_count = len(copytrap_events)
        
        if total_events == 0:
            coeff = Decimal("0")
        else:
            coeff = to_decimal(copytrap_count / total_events)
        
        return CopytrapResult(
            wallet_id=wallet_id,
            copytrap_coeff=coeff,
            copytrap_count=copytrap_count,
            total_events=total_events,
            events=copytrap_events,
        )
    
    def _detect_in_market(
        self,
        trades: list[dict[str, Any]],
        wallet_id: str,
        market_id: str,
        liquidity: Decimal,
    ) -> list[CopytrapEvent]:
        """Detect copytrap patterns within a single market."""
        events = []
        
        # Separate buys and sells
        buys = []
        sells = []
        
        for trade in trades:
            side = (trade.get("side") or "").upper()
            if side == "BUY":
                buys.append(trade)
            elif side == "SELL":
                sells.append(trade)
        
        # Look for matching buy-sell pairs
        used_sells = set()
        
        for buy in buys:
            buy_ts = parse_ts(buy.get("timestamp") or buy.get("ts") or buy.get("createdAt"))
            buy_size = to_decimal(buy.get("size", 0))
            buy_price = to_decimal(buy.get("price", 0))
            buy_notional = buy_size * buy_price
            
            if buy_ts is None or buy_size == 0:
                continue
            
            # Look for matching sell
            for i, sell in enumerate(sells):
                if i in used_sells:
                    continue
                
                sell_ts = parse_ts(sell.get("timestamp") or sell.get("ts") or sell.get("createdAt"))
                sell_size = to_decimal(sell.get("size", 0))
                
                if sell_ts is None or sell_size == 0:
                    continue
                
                # Check time window
                time_diff = abs((sell_ts - buy_ts).total_seconds())
                if time_diff > self.time_window_seconds:
                    continue
                
                # Check size match (±tolerance)
                if buy_size > 0:
                    size_diff_pct = abs(float(sell_size - buy_size) / float(buy_size))
                else:
                    size_diff_pct = 1.0
                
                if size_diff_pct > self.size_tolerance_pct:
                    continue
                
                # Check if it's a copytrap pattern
                is_low_liquidity = liquidity < self.min_liquidity_threshold
                is_small_amount = buy_notional < self.small_amount_threshold
                
                # At least one copytrap indicator must be present
                if is_low_liquidity or is_small_amount:
                    events.append(CopytrapEvent(
                        wallet_id=wallet_id,
                        market_id=market_id,
                        buy_trade=buy,
                        sell_trade=sell,
                        time_diff_seconds=time_diff,
                        size_diff_pct=size_diff_pct,
                        is_low_liquidity=is_low_liquidity,
                        is_small_amount=is_small_amount,
                    ))
                    used_sells.add(i)
                    break
        
        return events
    
    def passes_hard_filter(self, result: CopytrapResult) -> tuple[bool, list[str]]:
        """
        Check if wallet passes copytrap hard filter.
        
        A wallet with ANY copytrap coefficient > 0 fails.
        
        Args:
            result: CopytrapResult object
        
        Returns:
            Tuple of (passes, list of failure reasons)
        """
        if result.copytrap_coeff > 0:
            return False, [
                f"copytrap_coeff > 0: {result.copytrap_coeff:.4f} ({result.copytrap_count}/{result.total_events} events)"
            ]
        return True, []
