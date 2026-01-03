"""
Exit Manager Main Entry Point

Continuously monitors positions for exit conditions.
"""

import signal
import sys
import time
from typing import Optional

from libs.logging import setup_logging, get_logger, new_trace_id
from libs.utils import load_config, get_config_value

from services.exit_manager.service import ExitManagerService

logger = get_logger(__name__)


class ExitManagerRunner:
    """Runner for exit manager service."""
    
    def __init__(self, config: Optional[dict] = None):
        self.config = config or load_config()
        self.service = ExitManagerService(config=self.config)
        self._running = False
        
        self.interval = get_config_value(
            self.config,
            "schedules.exit_manager.interval_seconds",
            30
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
            "exit_manager_started",
            interval=self.interval,
        )
        
        while self._running:
            try:
                stats = self.service.process_all_positions()
                
                if stats.get("exits_triggered", 0) > 0:
                    logger.info("exit_cycle_complete", **stats)
                    
            except Exception as e:
                logger.error("exit_cycle_error", error=str(e))
            
            # Sleep
            for _ in range(self.interval):
                if not self._running:
                    break
                time.sleep(1)
        
        logger.info("exit_manager_stopped")


def main():
    setup_logging(service_name="exit_manager")
    logger.info("starting_exit_manager")
    runner = ExitManagerRunner()
    runner.run()


if __name__ == "__main__":
    main()
