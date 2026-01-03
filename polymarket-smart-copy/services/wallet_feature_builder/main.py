"""
Wallet Feature Builder Main Entry Point

Runs scheduled feature building for all wallets in profit pool.
"""

import signal
import sys
import time
from typing import Optional

from libs.logging import setup_logging, get_logger, new_trace_id
from libs.utils import load_config, get_config_value

from services.wallet_feature_builder.service import WalletFeatureBuilderService

logger = get_logger(__name__)


class WalletFeatureBuilderRunner:
    """Runner for wallet feature builder service."""
    
    def __init__(self, config: Optional[dict] = None):
        self.config = config or load_config()
        self.service = WalletFeatureBuilderService(config=self.config)
        self._running = False
        
        self.interval = get_config_value(
            self.config,
            "schedules.wallet_feature_builder.interval_seconds",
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
        Run a single feature building cycle.
        
        Returns:
            Stats dict
        """
        new_trace_id()
        now = time.time()
        
        if now - self._last_run < self.interval:
            return {}
        
        try:
            stats = self.service.build_features_for_all_wallets()
            self._last_run = now
            return stats
        except Exception as e:
            logger.error("feature_building_error", error=str(e))
            return {"error": str(e)}
    
    def run(self) -> None:
        """Run the service loop."""
        self._setup_signals()
        self._running = True
        
        logger.info(
            "wallet_feature_builder_started",
            interval=self.interval,
        )
        
        # Initial run
        try:
            stats = self.service.build_features_for_all_wallets()
            self._last_run = time.time()
            logger.info("initial_feature_building_complete", **stats)
        except Exception as e:
            logger.error("initial_feature_building_error", error=str(e))
        
        # Main loop
        while self._running:
            try:
                stats = self.run_once()
                if stats and "error" not in stats:
                    logger.debug("feature_building_cycle_complete", **stats)
            except Exception as e:
                logger.error("feature_building_cycle_error", error=str(e))
            
            # Sleep with interrupt check
            for _ in range(min(60, self.interval)):
                if not self._running:
                    break
                time.sleep(1)
        
        logger.info("wallet_feature_builder_stopped")


def main():
    """Main entry point."""
    setup_logging(service_name="wallet_feature_builder")
    
    logger.info("starting_wallet_feature_builder")
    
    runner = WalletFeatureBuilderRunner()
    runner.run()


if __name__ == "__main__":
    main()
