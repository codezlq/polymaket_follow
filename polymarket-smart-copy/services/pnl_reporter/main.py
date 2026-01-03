"""
PnL Reporter Main Entry Point

Generates periodic PnL snapshots and daily reports.
"""

import signal
import sys
import time
from datetime import datetime
from typing import Optional

from libs.logging import setup_logging, get_logger, new_trace_id
from libs.time_utils import utc_now
from libs.utils import load_config, get_config_value

from services.pnl_reporter.service import PnlReporterService

logger = get_logger(__name__)


class PnlReporterRunner:
    """Runner for PnL reporter service."""
    
    def __init__(self, config: Optional[dict] = None):
        self.config = config or load_config()
        self.service = PnlReporterService(config=self.config)
        self._running = False
        
        self.snapshot_interval = get_config_value(
            self.config,
            "schedules.pnl_reporter.snapshot_interval_seconds",
            3600  # hourly
        )
        self.daily_report_hour = get_config_value(
            self.config,
            "schedules.pnl_reporter.daily_report_hour",
            0  # midnight
        )
        
        self._last_snapshot = 0
        self._last_daily_report_date = None
    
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
            "pnl_reporter_started",
            snapshot_interval=self.snapshot_interval,
        )
        
        while self._running:
            now = time.time()
            current_time = utc_now()
            
            try:
                # Create snapshot
                if now - self._last_snapshot >= self.snapshot_interval:
                    self.service.create_snapshot()
                    self._last_snapshot = now
                
                # Daily report
                today = current_time.date()
                if (current_time.hour == self.daily_report_hour and 
                    self._last_daily_report_date != today):
                    self.service.generate_daily_report()
                    self._last_daily_report_date = today
                    
            except Exception as e:
                logger.error("pnl_reporter_error", error=str(e))
            
            # Sleep
            for _ in range(60):  # Check every minute
                if not self._running:
                    break
                time.sleep(1)
        
        logger.info("pnl_reporter_stopped")


def main():
    setup_logging(service_name="pnl_reporter")
    logger.info("starting_pnl_reporter")
    runner = PnlReporterRunner()
    runner.run()


if __name__ == "__main__":
    main()
