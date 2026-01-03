"""
Exit Manager Service - Manages position exits.
"""

from datetime import datetime
from decimal import Decimal
from typing import Any, Optional

from libs.idempotency import make_exit_action_id
from libs.logging import get_logger, new_trace_id
from libs.time_utils import utc_now, minutes_ago
from libs.utils import to_decimal, load_config, get_config_value

from services.order_executor.client import OrderExecutorClient
from services.signal_watcher.repo import SignalWatcherRepo
from services.exit_manager.repo import ExitActionRepo
from services.exit_manager.rules import (
    ResonanceExitRule,
    TimeExitRule,
    RiskExitRule,
    ExitRule,
)

logger = get_logger(__name__)


class ExitManagerService:
    """
    Service for managing position exits.
    
    Implements three exit strategies:
    1. Resonance: K-of-N smart wallets exiting
    2. Time: Max hold or idle timeout
    3. Risk: Stop loss, take profit, failures
    """
    
    def __init__(self, config: Optional[dict] = None):
        """
        Initialize service.
        
        Args:
            config: Configuration dict
        """
        self.config = config or load_config()
        
        self.exit_repo = ExitActionRepo()
        self.event_repo = SignalWatcherRepo()
        self.order_client = OrderExecutorClient()
        
        # Exit settings
        exit_config = get_config_value(self.config, "strategy.exit", {})
        
        # Initialize rules
        self.resonance_rule = ResonanceExitRule(
            k_threshold=exit_config.get("resonance_k", 3),
            window_seconds=600,
        )
        
        self.time_rule = TimeExitRule(
            max_hold_seconds=exit_config.get("max_hold_seconds", 86400),
            idle_seconds=exit_config.get("idle_seconds", 3600),
        )
        
        self.risk_rule = RiskExitRule(
            stop_loss_pct=exit_config.get("stop_loss_pct", -0.20),
            take_profit_pct=exit_config.get("take_profit_pct", 0.50),
        )
    
    def check_resonance_exit(
        self,
        position: dict[str, Any],
    ) -> Optional[ExitRule]:
        """
        Check resonance exit condition.
        
        Args:
            position: Position dict
        
        Returns:
            ExitRule if triggered
        """
        # Get recent exit events for this market
        # Exit events are SELL events for our BUY position (or vice versa)
        exit_side = "SELL"  # Assuming we're long
        
        events = self.event_repo.get_recent_events(
            market_id=position["market_id"],
            since_ts=minutes_ago(10),
            limit=100,
        )
        
        # Filter to exit events only
        exit_events = [
            {
                "wallet_id": e.wallet_id,
                "ts": e.ts,
                "size": float(e.size),
            }
            for e in events
            if e.side == exit_side
        ]
        
        return self.resonance_rule.check(position, exit_events)
    
    def check_time_exit(
        self,
        position: dict[str, Any],
    ) -> Optional[ExitRule]:
        """
        Check time exit condition.
        
        Args:
            position: Position dict
        
        Returns:
            ExitRule if triggered
        """
        # Get last signal time for this position
        last_signal_id = position.get("last_signal_id")
        last_signal_ts = None
        
        if last_signal_id:
            # Could look up signal, for now use position entry
            last_signal_ts = position.get("entry_ts")
        
        return self.time_rule.check(position, last_signal_ts)
    
    def check_risk_exit(
        self,
        position: dict[str, Any],
    ) -> Optional[ExitRule]:
        """
        Check risk exit condition.
        
        Args:
            position: Position dict
        
        Returns:
            ExitRule if triggered
        """
        # Get current price (would need market data)
        current_price = None  # TODO: Fetch from CLOB
        
        # Count consecutive failures
        consecutive_failures = 0  # TODO: Track from order history
        
        return self.risk_rule.check(position, current_price, consecutive_failures)
    
    def process_position(
        self,
        position: dict[str, Any],
    ) -> Optional[dict[str, Any]]:
        """
        Check all exit rules for a position.
        
        Args:
            position: Position dict
        
        Returns:
            Exit action result if triggered
        """
        # Check rules in order of priority
        exit_rule = None
        
        # 1. Risk (highest priority)
        exit_rule = self.check_risk_exit(position)
        
        # 2. Resonance
        if not exit_rule:
            exit_rule = self.check_resonance_exit(position)
        
        # 3. Time
        if not exit_rule:
            exit_rule = self.check_time_exit(position)
        
        if not exit_rule:
            return None
        
        # Create exit action with idempotency
        exit_action_id = make_exit_action_id(
            position_id=exit_rule.position_id,
            rule_type=exit_rule.rule_type,
            ts_bucket=utc_now(),
            bucket_seconds=300,  # 5 minute buckets
        )
        
        # Check idempotency
        existing = self.exit_repo.get_exit_action(exit_action_id)
        if existing:
            return {"skipped": "exit action already exists"}
        
        # Create exit action record
        action_data = {
            "exit_action_id": exit_action_id,
            "position_id": position.get("position_id"),
            "market_id": exit_rule.market_id,
            "outcome_id": exit_rule.outcome_id,
            "rule_type": exit_rule.rule_type,
            "rule_detail": exit_rule.detail,
            "action_type": exit_rule.action_type,
            "target_size": exit_rule.target_size,
            "status": "PENDING",
        }
        
        if not self.exit_repo.create_exit_action(action_data):
            return {"skipped": "exit action creation failed"}
        
        logger.info(
            "exit_triggered",
            exit_action_id=exit_action_id,
            rule_type=exit_rule.rule_type,
            action_type=exit_rule.action_type,
            market_id=exit_rule.market_id,
        )
        
        return {
            "exit_action_id": exit_action_id,
            "rule_type": exit_rule.rule_type,
            "action_type": exit_rule.action_type,
        }
    
    def execute_exit_action(
        self,
        exit_action_id: str,
    ) -> dict[str, Any]:
        """
        Execute an exit action.
        
        Args:
            exit_action_id: Exit action ID
        
        Returns:
            Execution result
        """
        action = self.exit_repo.get_exit_action(exit_action_id)
        if not action:
            return {"error": "exit action not found"}
        
        if action.status != "PENDING":
            return {"skipped": f"action status is {action.status}"}
        
        # Determine exit side (opposite of position)
        # Assuming we're long, exit side is SELL
        exit_side = "SELL"
        
        # Place exit order through order executor
        result = self.order_client.place_exit_order(
            market_id=action.market_id,
            outcome_id=action.outcome_id,
            side=exit_side,
            size=float(action.target_size),
            reason=action.rule_type,
        )
        
        if result.get("success"):
            self.exit_repo.update_action_status(
                exit_action_id=exit_action_id,
                status="COMPLETED",
            )
            
            logger.info(
                "exit_executed",
                exit_action_id=exit_action_id,
                rule_type=action.rule_type,
            )
        else:
            self.exit_repo.update_action_status(
                exit_action_id=exit_action_id,
                status="FAILED",
            )
        
        return result
    
    def process_all_positions(self) -> dict[str, Any]:
        """
        Check all open positions for exit conditions.
        
        Returns:
            Stats dict
        """
        new_trace_id()
        
        positions = self.order_client.get_open_positions()
        
        stats = {
            "positions_checked": 0,
            "exits_triggered": 0,
            "exits_executed": 0,
            "errors": 0,
        }
        
        for position in positions:
            try:
                stats["positions_checked"] += 1
                
                result = self.process_position(position)
                
                if result and result.get("exit_action_id"):
                    stats["exits_triggered"] += 1
                    
                    # Execute the exit
                    exec_result = self.execute_exit_action(result["exit_action_id"])
                    
                    if exec_result.get("success"):
                        stats["exits_executed"] += 1
                        
            except Exception as e:
                logger.error(
                    "position_exit_error",
                    position_id=str(position.get("position_id")),
                    error=str(e),
                )
                stats["errors"] += 1
        
        # Also execute any pending actions
        pending = self.exit_repo.get_pending_actions()
        for action in pending:
            try:
                result = self.execute_exit_action(action.exit_action_id)
                if result.get("success"):
                    stats["exits_executed"] += 1
            except Exception as e:
                logger.error(
                    "pending_exit_error",
                    exit_action_id=action.exit_action_id,
                    error=str(e),
                )
        
        if stats["exits_triggered"] > 0:
            logger.info("exit_manager_cycle_complete", **stats)
        
        return stats
