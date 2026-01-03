"""
Order Executor Service - Executes copy trades.
"""

from decimal import Decimal
from typing import Any, Optional

from libs.idempotency import make_client_order_id, make_fill_id
from libs.logging import get_logger, new_trace_id
from libs.redis_client import get_redis_client, RedisClient
from libs.time_utils import utc_now
from libs.utils import to_decimal, load_config, get_config_value

from services.signal_aggregator.client import SignalAggregatorClient
from services.order_executor.repo import OrderRepo, FillRepo, PositionRepo
from services.order_executor.execution import OrderExecutor, OrderRequest, OrderResult

logger = get_logger(__name__)


class OrderExecutorService:
    """
    Service for executing copy trades.
    
    Responsibilities:
    - Consume signals from Redis stream or database
    - Calculate order size
    - Execute orders (dry-run or real)
    - Track order status and fills
    - Update positions
    """
    
    def __init__(
        self,
        config: Optional[dict] = None,
        redis_client: Optional[RedisClient] = None,
    ):
        """
        Initialize service.
        
        Args:
            config: Configuration dict
            redis_client: Redis client for stream operations
        """
        self.config = config or load_config()
        self.redis = redis_client or get_redis_client()
        
        self.order_repo = OrderRepo()
        self.fill_repo = FillRepo()
        self.position_repo = PositionRepo()
        self.signal_client = SignalAggregatorClient()
        
        # Settings
        self.dry_run = get_config_value(
            self.config, "strategy.execution.dry_run", True
        )
        self.min_copy_amount = to_decimal(
            get_config_value(self.config, "strategy.execution.min_copy_amount", 20)
        )
        self.max_slippage_bps = get_config_value(
            self.config, "strategy.execution.max_slippage_bps", 50
        )
        
        # Stream settings
        self.input_stream = get_config_value(
            self.config, "redis.streams.signals", "stream:signals"
        )
        self.consumer_group = "order_executor"
        self.consumer_name = "executor_1"
        
        # Initialize executor
        self.executor = OrderExecutor(dry_run=self.dry_run)
        
        # Ensure consumer group exists
        self.redis.stream_create_group(
            self.input_stream,
            self.consumer_group,
            start_id="$",
            mkstream=True,
        )
    
    def process_signal(self, signal_id: str) -> dict[str, Any]:
        """
        Process a single signal and create order.
        
        Args:
            signal_id: Signal identifier
        
        Returns:
            Result dict
        """
        # Get signal details
        signal = self.signal_client.get_signal(signal_id)
        if not signal:
            return {"error": f"signal not found: {signal_id}"}
        
        if signal["status"] != "NEW":
            return {"skipped": f"signal status is {signal['status']}"}
        
        # Generate idempotent client order ID
        client_order_id = make_client_order_id(signal_id, version=1)
        
        # Check if order already exists (idempotency)
        existing_order = self.order_repo.get_order_by_client_id(client_order_id)
        if existing_order:
            return {"skipped": "order already exists", "order_id": str(existing_order.order_id)}
        
        # Calculate order size
        notional = to_decimal(signal["suggested_notional"])
        if notional < self.min_copy_amount:
            notional = self.min_copy_amount
        
        # Get price for size calculation (assume 0.5 as default)
        price = Decimal("0.5")
        size = notional / price
        
        # Create order request
        request = OrderRequest(
            signal_id=signal_id,
            market_id=signal["market_id"],
            outcome_id=signal.get("outcome_id"),
            side=signal["side"],
            size=size,
            notional=notional,
            max_slippage_bps=self.max_slippage_bps,
        )
        
        # Create order record
        order_data = {
            "client_order_id": client_order_id,
            "signal_id": signal_id,
            "market_id": signal["market_id"],
            "outcome_id": signal.get("outcome_id"),
            "side": signal["side"],
            "order_type": "LIMIT",
            "price": price,
            "size": size,
            "notional": notional,
            "status": "NEW",
            "is_dry_run": self.dry_run,
        }
        
        order_id = self.order_repo.create_order(order_data)
        if not order_id:
            return {"skipped": "order creation failed (idempotent)"}
        
        # Execute order
        result = self.executor.execute_order(request)
        
        if result.success:
            # Update order status
            self.order_repo.update_order_status(
                order_id=order_id,
                status="FILLED" if result.filled_size > 0 else "PLACED",
                exchange_order_id=result.exchange_order_id,
                filled_size=result.filled_size,
                avg_fill_price=result.avg_price,
            )
            
            # Create fill record
            if result.filled_size > 0:
                fill_id = make_fill_id(
                    order_id=str(order_id),
                    fill_ts=utc_now(),
                    price=result.avg_price,
                    size=result.filled_size,
                )
                
                self.fill_repo.create_fill({
                    "fill_id": fill_id,
                    "order_id": order_id,
                    "price": result.avg_price,
                    "size": result.filled_size,
                    "notional": result.avg_price * result.filled_size,
                    "ts": utc_now(),
                })
                
                # Update position
                size_delta = result.filled_size if signal["side"] == "BUY" else -result.filled_size
                self.position_repo.upsert_position(
                    market_id=signal["market_id"],
                    outcome_id=signal.get("outcome_id"),
                    size_delta=size_delta,
                    price=result.avg_price,
                    signal_id=signal_id,
                )
            
            # Update signal status
            self.signal_client.update_signal_status(signal_id, "ORDERED")
            
            logger.info(
                "order_executed",
                signal_id=signal_id,
                order_id=str(order_id),
                filled_size=str(result.filled_size),
                dry_run=self.dry_run,
            )
            
            return {
                "success": True,
                "order_id": str(order_id),
                "filled_size": float(result.filled_size),
                "dry_run": self.dry_run,
            }
        else:
            # Order failed
            self.order_repo.update_order_status(
                order_id=order_id,
                status="FAILED",
                error_message=result.error,
            )
            
            logger.error(
                "order_failed",
                signal_id=signal_id,
                order_id=str(order_id),
                error=result.error,
            )
            
            return {
                "success": False,
                "order_id": str(order_id),
                "error": result.error,
            }
    
    def process_new_signals(self) -> dict[str, Any]:
        """
        Process all new signals.
        
        Returns:
            Stats dict
        """
        new_trace_id()
        
        signals = self.signal_client.get_new_signals(limit=50)
        
        stats = {
            "signals_processed": 0,
            "orders_created": 0,
            "orders_failed": 0,
            "skipped": 0,
        }
        
        for signal in signals:
            try:
                result = self.process_signal(signal["signal_id"])
                stats["signals_processed"] += 1
                
                if result.get("success"):
                    stats["orders_created"] += 1
                elif result.get("error"):
                    stats["orders_failed"] += 1
                else:
                    stats["skipped"] += 1
                    
            except Exception as e:
                logger.error(
                    "signal_processing_error",
                    signal_id=signal["signal_id"],
                    error=str(e),
                )
                stats["orders_failed"] += 1
        
        if stats["signals_processed"] > 0:
            logger.info("signals_processed", **stats)
        
        return stats
    
    def sync_pending_orders(self) -> int:
        """
        Sync status of pending orders.
        
        Returns:
            Number of orders synced
        """
        pending = self.order_repo.get_pending_orders()
        synced = 0
        
        for order in pending:
            if not order.exchange_order_id:
                continue
            
            try:
                status = self.executor.check_order_status(order.exchange_order_id)
                
                if status.get("status") == "FILLED":
                    self.order_repo.update_order_status(
                        order_id=order.order_id,
                        status="FILLED",
                        filled_size=status.get("filled_size"),
                        avg_fill_price=status.get("avg_price"),
                    )
                    synced += 1
                    
            except Exception as e:
                logger.error(
                    "order_sync_error",
                    order_id=str(order.order_id),
                    error=str(e),
                )
        
        return synced
