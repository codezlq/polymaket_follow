"""
Signal Aggregator Main Entry Point

Continuously aggregates wallet events into copy signals.
"""

import signal
import sys
import time
from typing import Optional

from libs.logging import setup_logging, get_logger, new_trace_id
from libs.utils import load_config, get_config_value

from services.signal_aggregator.service import SignalAggregatorService

logger = get_logger(__name__)


class SignalAggregatorRunner:
    """Runner for signal aggregator service."""
    
    def __init__(self, config: Optional[dict] = None):
        self.config = config or load_config()
        self.service = SignalAggregatorService(config=self.config)
        self._running = False
        
        self.interval = get_config_value(
            self.config,
            "schedules.signal_aggregator.interval_seconds",
            5
        )
    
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
        
        logger.info(
            "signal_aggregator_started",
            interval=self.interval,
        )
        
        while self._running:
            try:
                stats = self.service.process_signals()
                
                if stats.get("signals_generated", 0) > 0:
                    logger.info("aggregation_cycle_complete", **stats)
                    
            except Exception as e:
                logger.error("aggregation_cycle_error", error=str(e))
            
            # Sleep
            for _ in range(self.interval):
                if not self._running:
                    break
                time.sleep(1)
        
        logger.info("signal_aggregator_stopped")


def main():
    setup_logging(service_name="signal_aggregator")
    logger.info("starting_signal_aggregator")
    runner = SignalAggregatorRunner()
    runner.run()


if __name__ == "__main__":
    main()
