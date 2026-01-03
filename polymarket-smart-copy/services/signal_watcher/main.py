"""
Signal Watcher Main Entry Point

Continuously polls smart wallets for new trades.
"""

import signal
import sys
import time
from typing import Optional

from libs.logging import setup_logging, get_logger, new_trace_id
from libs.utils import load_config, get_config_value

from services.signal_watcher.service import SignalWatcherService

logger = get_logger(__name__)


class SignalWatcherRunner:
    """Runner for signal watcher service."""
    
    def __init__(self, config: Optional[dict] = None):
        self.config = config or load_config()
        self.service = SignalWatcherService(config=self.config)
        self._running = False
        
        self.poll_interval = get_config_value(
            self.config,
            "schedules.signal_watcher.poll_interval_seconds",
            15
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
            "signal_watcher_started",
            poll_interval=self.poll_interval,
        )
        
        while self._running:
            try:
                stats = self.service.poll_all_wallets()
                
                if stats.get("events_found", 0) > 0:
                    logger.info("poll_cycle_complete", **stats)
                    
            except Exception as e:
                logger.error("poll_cycle_error", error=str(e))
            
            # Sleep with interrupt check
            for _ in range(self.poll_interval):
                if not self._running:
                    break
                time.sleep(1)
        
        logger.info("signal_watcher_stopped")


def main():
    setup_logging(service_name="signal_watcher")
    logger.info("starting_signal_watcher")
    runner = SignalWatcherRunner()
    runner.run()


if __name__ == "__main__":
    main()
