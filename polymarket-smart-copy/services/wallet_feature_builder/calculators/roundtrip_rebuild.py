"""
Round Trip Rebuilder - Reconstructs trading round trips from events.

A round trip is a complete cycle from position 0 -> non-zero -> back to 0.
Used for hold time calculation and trade analysis.
"""

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any, Optional

from libs.time_utils import parse_ts
from libs.utils import to_decimal


@dataclass
class RoundTrip:
    """Represents a complete trading round trip."""
    wallet_id: str
    market_id: str
    outcome_id: Optional[str] = None
    
    # Timing
    entry_ts: Optional[datetime] = None
    exit_ts: Optional[datetime] = None
    hold_time_seconds: Decimal = Decimal("0")
    
    # Prices
    entry_price: Decimal = Decimal("0")
    exit_price: Decimal = Decimal("0")
    
    # Size and PnL
    size: Decimal = Decimal("0")
    pnl: Decimal = Decimal("0")
    roi: Decimal = Decimal("0")
    
    # Flags
    is_flip: bool = False  # Quick reversal
    is_complete: bool = False
    
    # Accumulated data
    trades: list[dict[str, Any]] = field(default_factory=list)


class RoundTripRebuilder:
    """
    Rebuilds round trips from trading events.
    
    A round trip starts when position goes from 0 to non-zero,
    and ends when position returns to 0 (or close to it).
    """
    
    def __init__(
        self,
        flip_threshold_seconds: int = 60,
        position_epsilon: Decimal = Decimal("0.0001"),
    ):
        """
        Initialize rebuilder.
        
        Args:
            flip_threshold_seconds: Max seconds for a trade to be considered a flip
            position_epsilon: Threshold for considering position as zero
        """
        self.flip_threshold_seconds = flip_threshold_seconds
        self.position_epsilon = position_epsilon
    
    def rebuild(
        self,
        trades: list[dict[str, Any]],
        wallet_id: str,
    ) -> list[RoundTrip]:
        """
        Rebuild round trips from trades.
        
        Args:
            trades: List of trade dicts (should be sorted by time)
            wallet_id: Wallet address
        
        Returns:
            List of RoundTrip objects
        """
        if not trades:
            return []
        
        # Sort trades by timestamp
        sorted_trades = sorted(
            trades,
            key=lambda t: parse_ts(t.get("timestamp") or t.get("ts") or t.get("createdAt")) or datetime.min
        )
        
        # Group by market/outcome
        by_market: dict[tuple[str, Optional[str]], list[dict]] = {}
        
        for trade in sorted_trades:
            market_id = trade.get("market_id") or trade.get("market") or trade.get("conditionId")
            outcome_id = trade.get("outcome_id") or trade.get("outcome") or trade.get("outcomeIndex")
            
            key = (str(market_id), str(outcome_id) if outcome_id else None)
            if key not in by_market:
                by_market[key] = []
            by_market[key].append(trade)
        
        # Rebuild round trips for each market
        all_trips = []
        
        for (market_id, outcome_id), market_trades in by_market.items():
            trips = self._rebuild_for_market(
                trades=market_trades,
                wallet_id=wallet_id,
                market_id=market_id,
                outcome_id=outcome_id,
            )
            all_trips.extend(trips)
        
        return all_trips
    
    def _rebuild_for_market(
        self,
        trades: list[dict[str, Any]],
        wallet_id: str,
        market_id: str,
        outcome_id: Optional[str],
    ) -> list[RoundTrip]:
        """Rebuild round trips for a single market."""
        round_trips = []
        
        current_trip: Optional[RoundTrip] = None
        position = Decimal("0")
        cost_basis = Decimal("0")
        
        for trade in trades:
            ts = parse_ts(trade.get("timestamp") or trade.get("ts") or trade.get("createdAt"))
            side = (trade.get("side") or "").upper()
            price = to_decimal(trade.get("price", 0))
            size = to_decimal(trade.get("size", 0))
            
            if not ts or not side or size == 0:
                continue
            
            # Determine position change
            if side == "BUY":
                delta = size
            else:  # SELL
                delta = -size
            
            # Start new round trip if position is zero
            if abs(position) < self.position_epsilon and delta != 0:
                current_trip = RoundTrip(
                    wallet_id=wallet_id,
                    market_id=market_id,
                    outcome_id=outcome_id,
                    entry_ts=ts,
                    entry_price=price,
                    trades=[trade],
                )
                position = delta
                cost_basis = price * abs(delta)
            
            elif current_trip is not None:
                # Add trade to current trip
                current_trip.trades.append(trade)
                
                old_position = position
                position += delta
                
                # Update cost basis for buys
                if delta > 0:
                    cost_basis += price * delta
                
                # Check if round trip is complete
                if abs(position) < self.position_epsilon:
                    # Calculate round trip stats
                    current_trip.exit_ts = ts
                    current_trip.exit_price = price
                    current_trip.is_complete = True
                    
                    # Size is max position held
                    max_size = max(
                        abs(to_decimal(t.get("size", 0)))
                        for t in current_trip.trades
                    )
                    current_trip.size = max_size
                    
                    # Hold time
                    if current_trip.entry_ts and current_trip.exit_ts:
                        hold_seconds = (current_trip.exit_ts - current_trip.entry_ts).total_seconds()
                        current_trip.hold_time_seconds = to_decimal(hold_seconds)
                        
                        # Check for flip (quick reversal)
                        current_trip.is_flip = hold_seconds <= self.flip_threshold_seconds
                    
                    # Calculate PnL
                    total_buy = sum(
                        to_decimal(t.get("price", 0)) * to_decimal(t.get("size", 0))
                        for t in current_trip.trades
                        if (t.get("side") or "").upper() == "BUY"
                    )
                    total_sell = sum(
                        to_decimal(t.get("price", 0)) * to_decimal(t.get("size", 0))
                        for t in current_trip.trades
                        if (t.get("side") or "").upper() == "SELL"
                    )
                    
                    current_trip.pnl = total_sell - total_buy
                    
                    if total_buy > 0:
                        current_trip.roi = current_trip.pnl / total_buy
                    
                    # Add completed trip
                    round_trips.append(current_trip)
                    
                    # Reset
                    current_trip = None
                    position = Decimal("0")
                    cost_basis = Decimal("0")
        
        # Handle incomplete trip (still holding position)
        if current_trip is not None and abs(position) >= self.position_epsilon:
            current_trip.is_complete = False
            current_trip.size = abs(position)
            round_trips.append(current_trip)
        
        return round_trips
    
    def get_stats(self, round_trips: list[RoundTrip]) -> dict[str, Any]:
        """
        Calculate aggregate statistics from round trips.
        
        Args:
            round_trips: List of RoundTrip objects
        
        Returns:
            Stats dict with median/avg hold time, flip rate, etc.
        """
        if not round_trips:
            return {
                "total_trips": 0,
                "complete_trips": 0,
                "median_hold_seconds": 0,
                "avg_hold_seconds": 0,
                "flip_rate": 0,
                "total_pnl": 0,
            }
        
        complete_trips = [rt for rt in round_trips if rt.is_complete]
        
        if not complete_trips:
            return {
                "total_trips": len(round_trips),
                "complete_trips": 0,
                "median_hold_seconds": 0,
                "avg_hold_seconds": 0,
                "flip_rate": 0,
                "total_pnl": sum(float(rt.pnl) for rt in round_trips),
            }
        
        # Hold times
        hold_times = sorted([float(rt.hold_time_seconds) for rt in complete_trips])
        
        # Median
        n = len(hold_times)
        if n % 2 == 0:
            median_hold = (hold_times[n//2 - 1] + hold_times[n//2]) / 2
        else:
            median_hold = hold_times[n//2]
        
        # Average
        avg_hold = sum(hold_times) / len(hold_times)
        
        # Flip rate
        flip_count = sum(1 for rt in complete_trips if rt.is_flip)
        flip_rate = flip_count / len(complete_trips)
        
        # Total PnL
        total_pnl = sum(float(rt.pnl) for rt in complete_trips)
        
        return {
            "total_trips": len(round_trips),
            "complete_trips": len(complete_trips),
            "median_hold_seconds": median_hold,
            "avg_hold_seconds": avg_hold,
            "flip_rate": flip_rate,
            "total_pnl": total_pnl,
        }
