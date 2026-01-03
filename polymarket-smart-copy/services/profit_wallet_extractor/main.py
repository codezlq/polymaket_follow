"""
Profit Wallet Extractor Main Entry Point

Runs scheduled extraction of profitable wallets from resolved markets.
"""

import signal
import sys
import time
from typing import Optional

from libs.logging import setup_logging, get_logger, new_trace_id
from libs.utils import load_config, get_config_value

from services.profit_wallet_extractor.service import ProfitWalletExtractorService

logger = get_logger(__name__)


class ProfitWalletExtractorRunner:
    """Runner for profit wallet extractor service."""
    
    def __init__(self, config: Optional[dict] = None):
        self.config = config or load_config()
        self.service = ProfitWalletExtractorService(config=self.config)
        self._running = False
        
        self.interval = get_config_value(
            self.config,
            "schedules.profit_wallet_extractor.interval_seconds",
            3600  # hourly
        )
        
        self._last_run = 0
    
    def _setup_signals(self) -> None:
        """Setup graceful shutdown handlers."""
        def handle_signal(signum, frame):
            logger.info("shutdown_signal_received", signal=signum)
            self._running = False
        
        signal.signal(signal.SIGTERM, handle_signal)
        signal.signal(signal.SIGINT, handle_signal)
    
    def run_once(self) -> dict:
        """
        Run a single extraction cycle.
        
        Returns:
            Extraction stats
        """
        new_trace_id()
        now = time.time()
        
        if now - self._last_run < self.interval:
            return {}
        
        try:
            stats = self.service.process_resolved_markets()
            self._last_run = now
            return stats
        except Exception as e:
            logger.error("extraction_error", error=str(e))
            return {"error": str(e)}
    
    def run(self) -> None:
        """Run the service loop."""
        self._setup_signals()
        self._running = True
        
        logger.info(
            "profit_wallet_extractor_started",
            interval=self.interval,
        )
        
        # Initial run
        try:
            stats = self.service.process_resolved_markets()
            self._last_run = time.time()
            logger.info("initial_extraction_complete", **stats)
        except Exception as e:
            logger.error("initial_extraction_error", error=str(e))
        
        # Main loop
        while self._running:
            try:
                stats = self.run_once()
                if stats and "error" not in stats:
                    logger.debug("extraction_cycle_complete", **stats)
            except Exception as e:
                logger.error("extraction_cycle_error", error=str(e))
            
            # Sleep with interrupt check
            for _ in range(min(60, self.interval)):
                if not self._running:
                    break
                time.sleep(1)
        
        logger.info("profit_wallet_extractor_stopped")


def main():
    """Main entry point."""
    setup_logging(service_name="profit_wallet_extractor")
    
    logger.info("starting_profit_wallet_extractor")
    
    runner = ProfitWalletExtractorRunner()
    runner.run()


if __name__ == "__main__":
    main()
