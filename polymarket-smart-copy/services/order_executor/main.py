"""
Order Executor Main Entry Point

Continuously processes signals and executes orders.
"""

import signal
import sys
import time
from typing import Optional

from libs.logging import setup_logging, get_logger, new_trace_id
from libs.utils import load_config, get_config_value

from services.order_executor.service import OrderExecutorService

logger = get_logger(__name__)


class OrderExecutorRunner:
    """Runner for order executor service."""
    
    def __init__(self, config: Optional[dict] = None):
        self.config = config or load_config()
        self.service = OrderExecutorService(config=self.config)
        self._running = False
        
        self.interval = 5  # Check every 5 seconds
    
    def _setup_signals(self) -> None:
        def handle_signal(signum, frame):
            logger.info("shutdown_signal_received", signal=signum)
            self._running = False
        
        signal.signal(signal.SIGTERM, handle_signal)
        signal.signal(signal.SIGINT, handle_signal)
    
    def run(self) -> None:
        """Run the service loop."""
        self._setup_signals()
        self._running = True
        
        dry_run = get_config_value(self.config, "strategy.execution.dry_run", True)
        
        logger.info(
            "order_executor_started",
            dry_run=dry_run,
        )
        
        while self._running:
            try:
                # Process new signals
                stats = self.service.process_new_signals()
                
                if stats.get("orders_created", 0) > 0:
                    logger.info("execution_cycle_complete", **stats)
                
                # Sync pending orders
                synced = self.service.sync_pending_orders()
                if synced > 0:
                    logger.info("orders_synced", count=synced)
                    
            except Exception as e:
                logger.error("execution_cycle_error", error=str(e))
            
            # Sleep
            for _ in range(self.interval):
                if not self._running:
                    break
                time.sleep(1)
        
        logger.info("order_executor_stopped")


def main():
    setup_logging(service_name="order_executor")
    logger.info("starting_order_executor")
    runner = OrderExecutorRunner()
    runner.run()


if __name__ == "__main__":
    main()
