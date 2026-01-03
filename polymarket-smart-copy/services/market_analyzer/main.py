"""
Market Analyzer Main Entry Point

Runs scheduled tasks to sync markets from Gamma API.
"""

import signal
import sys
import time
from datetime import datetime
from typing import Optional

from libs.logging import setup_logging, get_logger, new_trace_id
from libs.utils import load_config, get_config_value

from services.market_analyzer.service import MarketAnalyzerService

logger = get_logger(__name__)


class MarketAnalyzerRunner:
    """Runner for market analyzer service."""
    
    def __init__(self, config: Optional[dict] = None):
        self.config = config or load_config()
        self.service = MarketAnalyzerService(config=self.config)
        self._running = False
        
        # Schedule intervals
        self.active_interval = get_config_value(
            self.config, 
            "schedules.market_analyzer.active_interval_seconds",
            300  # 5 minutes
        )
        self.resolved_interval = get_config_value(
            self.config,
            "schedules.market_analyzer.resolved_interval_seconds",
            86400  # daily
        )
        
        self._last_active_sync = 0
        self._last_resolved_sync = 0
    
    def _setup_signals(self) -> None:
        """Setup graceful shutdown handlers."""
        def handle_signal(signum, frame):
            logger.info("shutdown_signal_received", signal=signum)
            self._running = False
        
        signal.signal(signal.SIGTERM, handle_signal)
        signal.signal(signal.SIGINT, handle_signal)
    
    def run_once(self) -> dict[str, int]:
        """
        Run a single sync cycle.
        
        Returns:
            Dict with sync counts
        """
        new_trace_id()
        now = time.time()
        results = {}
        
        # Sync active markets
        if now - self._last_active_sync >= self.active_interval:
            try:
                count = self.service.sync_active_markets()
                results["active"] = count
                self._last_active_sync = now
            except Exception as e:
                logger.error("active_sync_error", error=str(e))
                results["active_error"] = str(e)
        
        # Sync resolved markets
        if now - self._last_resolved_sync >= self.resolved_interval:
            try:
                count = self.service.sync_resolved_markets()
                results["resolved"] = count
                self._last_resolved_sync = now
            except Exception as e:
                logger.error("resolved_sync_error", error=str(e))
                results["resolved_error"] = str(e)
        
        return results
    
    def run(self) -> None:
        """Run the service loop."""
        self._setup_signals()
        self._running = True
        
        logger.info(
            "market_analyzer_started",
            active_interval=self.active_interval,
            resolved_interval=self.resolved_interval,
        )
        
        # Initial sync
        try:
            results = self.run_once()
            logger.info("initial_sync_complete", **results)
        except Exception as e:
            logger.error("initial_sync_error", error=str(e))
        
        # Main loop
        while self._running:
            try:
                results = self.run_once()
                if results:
                    logger.debug("sync_cycle_complete", **results)
            except Exception as e:
                logger.error("sync_cycle_error", error=str(e))
            
            # Sleep with interrupt check
            for _ in range(min(60, self.active_interval)):
                if not self._running:
                    break
                time.sleep(1)
        
        logger.info("market_analyzer_stopped")


def main():
    """Main entry point."""
    setup_logging(service_name="market_analyzer")
    
    logger.info("starting_market_analyzer")
    
    runner = MarketAnalyzerRunner()
    runner.run()


if __name__ == "__main__":
    main()
