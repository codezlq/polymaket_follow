"""
Exit Rules - Defines exit conditions and actions.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Optional

from libs.time_utils import utc_now
from libs.utils import to_decimal


@dataclass
class ExitRule:
    """Base exit rule."""
    rule_type: str
    position_id: str
    market_id: str
    outcome_id: Optional[str]
    action_type: str  # REDUCE or CLOSE
    target_size: Decimal
    detail: dict[str, Any]


class ResonanceExitRule:
    """
    Resonance exit rule.
    
    Triggers when K-of-N smart wallets exit the same position.
    """
    
    def __init__(
        self,
        k_threshold: int = 3,
        window_seconds: int = 600,
    ):
        """
        Initialize rule.
        
        Args:
            k_threshold: Minimum wallets needed for resonance
            window_seconds: Time window to check
        """
        self.k_threshold = k_threshold
        self.window_seconds = window_seconds
    
    def check(
        self,
        position: dict[str, Any],
        exit_events: list[dict[str, Any]],
    ) -> Optional[ExitRule]:
        """
        Check if resonance exit should trigger.
        
        Args:
            position: Position dict
            exit_events: List of smart wallet exit events
        
        Returns:
            ExitRule if triggered, None otherwise
        """
        if not exit_events:
            return None
        
        # Count unique wallets exiting in window
        window_start = utc_now() - timedelta(seconds=self.window_seconds)
        
        exiting_wallets = set()
        for event in exit_events:
            event_ts = event.get("ts")
            if event_ts and event_ts >= window_start:
                exiting_wallets.add(event["wallet_id"])
        
        if len(exiting_wallets) >= self.k_threshold:
            return ExitRule(
                rule_type="RESONANCE",
                position_id=str(position["position_id"]),
                market_id=position["market_id"],
                outcome_id=position.get("outcome_id"),
                action_type="CLOSE",
                target_size=to_decimal(position["net_size"]),
                detail={
                    "k_triggered": len(exiting_wallets),
                    "k_threshold": self.k_threshold,
                    "wallets": list(exiting_wallets)[:10],
                },
            )
        
        return None


class TimeExitRule:
    """
    Time-based exit rule.
    
    Triggers on:
    - Max hold time exceeded
    - Idle time (no new signals) exceeded
    """
    
    def __init__(
        self,
        max_hold_seconds: int = 86400,
        idle_seconds: int = 3600,
    ):
        """
        Initialize rule.
        
        Args:
            max_hold_seconds: Maximum position hold time
            idle_seconds: Time without new signals before exit
        """
        self.max_hold_seconds = max_hold_seconds
        self.idle_seconds = idle_seconds
    
    def check(
        self,
        position: dict[str, Any],
        last_signal_ts: Optional[datetime] = None,
    ) -> Optional[ExitRule]:
        """
        Check if time exit should trigger.
        
        Args:
            position: Position dict
            last_signal_ts: Time of last signal for this position
        
        Returns:
            ExitRule if triggered, None otherwise
        """
        now = utc_now()
        entry_ts = position.get("entry_ts")
        
        if not entry_ts:
            return None
        
        # Check max hold time
        hold_time = (now - entry_ts).total_seconds()
        
        if hold_time >= self.max_hold_seconds:
            return ExitRule(
                rule_type="TIME",
                position_id=str(position["position_id"]),
                market_id=position["market_id"],
                outcome_id=position.get("outcome_id"),
                action_type="CLOSE",
                target_size=to_decimal(position["net_size"]),
                detail={
                    "reason": "max_hold_time",
                    "hold_seconds": hold_time,
                    "max_seconds": self.max_hold_seconds,
                },
            )
        
        # Check idle time
        if last_signal_ts:
            idle_time = (now - last_signal_ts).total_seconds()
            
            if idle_time >= self.idle_seconds:
                return ExitRule(
                    rule_type="TIME",
                    position_id=str(position["position_id"]),
                    market_id=position["market_id"],
                    outcome_id=position.get("outcome_id"),
                    action_type="REDUCE",  # Gradual exit for idle
                    target_size=to_decimal(position["net_size"]) * Decimal("0.5"),
                    detail={
                        "reason": "idle_timeout",
                        "idle_seconds": idle_time,
                        "idle_threshold": self.idle_seconds,
                    },
                )
        
        return None


class RiskExitRule:
    """
    Risk-based exit rule.
    
    Triggers on:
    - Stop loss
    - Liquidity deterioration
    - Consecutive failures
    """
    
    def __init__(
        self,
        stop_loss_pct: float = -0.20,
        take_profit_pct: float = 0.50,
        max_consecutive_failures: int = 3,
    ):
        """
        Initialize rule.
        
        Args:
            stop_loss_pct: Stop loss percentage (negative)
            take_profit_pct: Take profit percentage
            max_consecutive_failures: Max failures before exit
        """
        self.stop_loss_pct = stop_loss_pct
        self.take_profit_pct = take_profit_pct
        self.max_consecutive_failures = max_consecutive_failures
    
    def check(
        self,
        position: dict[str, Any],
        current_price: Optional[Decimal] = None,
        consecutive_failures: int = 0,
    ) -> Optional[ExitRule]:
        """
        Check if risk exit should trigger.
        
        Args:
            position: Position dict
            current_price: Current market price
            consecutive_failures: Number of consecutive order failures
        
        Returns:
            ExitRule if triggered, None otherwise
        """
        # Check consecutive failures
        if consecutive_failures >= self.max_consecutive_failures:
            return ExitRule(
                rule_type="RISK",
                position_id=str(position["position_id"]),
                market_id=position["market_id"],
                outcome_id=position.get("outcome_id"),
                action_type="CLOSE",
                target_size=to_decimal(position["net_size"]),
                detail={
                    "reason": "consecutive_failures",
                    "failures": consecutive_failures,
                    "threshold": self.max_consecutive_failures,
                },
            )
        
        # Check PnL-based exits
        if current_price is not None:
            entry_price = to_decimal(position.get("avg_entry_price", 0))
            
            if entry_price > 0:
                pnl_pct = float((current_price - entry_price) / entry_price)
                
                # Stop loss
                if pnl_pct <= self.stop_loss_pct:
                    return ExitRule(
                        rule_type="RISK",
                        position_id=str(position["position_id"]),
                        market_id=position["market_id"],
                        outcome_id=position.get("outcome_id"),
                        action_type="CLOSE",
                        target_size=to_decimal(position["net_size"]),
                        detail={
                            "reason": "stop_loss",
                            "pnl_pct": pnl_pct,
                            "stop_loss_pct": self.stop_loss_pct,
                        },
                    )
                
                # Take profit
                if pnl_pct >= self.take_profit_pct:
                    return ExitRule(
                        rule_type="RISK",
                        position_id=str(position["position_id"]),
                        market_id=position["market_id"],
                        outcome_id=position.get("outcome_id"),
                        action_type="REDUCE",  # Take partial profit
                        target_size=to_decimal(position["net_size"]) * Decimal("0.5"),
                        detail={
                            "reason": "take_profit",
                            "pnl_pct": pnl_pct,
                            "take_profit_pct": self.take_profit_pct,
                        },
                    )
        
        return None
