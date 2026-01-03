"""
Notifier Main Entry Point

Sends notifications for signals, orders, and alerts.
"""

import signal
import sys
import time
from typing import Optional

from libs.logging import setup_logging, get_logger, new_trace_id
from libs.utils import load_config, get_config_value

from services.notifier.service import NotifierService

logger = get_logger(__name__)


class NotifierRunner:
    """Runner for notifier service."""
    
    def __init__(self, config: Optional[dict] = None):
        self.config = config or load_config()
        self.service = NotifierService(config=self.config)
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
        
        enabled = get_config_value(self.config, "notify.wecom.enabled", False)
        
        logger.info(
            "notifier_started",
            enabled=enabled,
        )
        
        while self._running:
            try:
                # Process pending notifications
                processed = self.service.process_pending()
                
                if processed > 0:
                    logger.info("notifications_sent", count=processed)
                
                # Retry failed (less frequently)
                retried = self.service.retry_failed()
                
                if retried > 0:
                    logger.info("notifications_retried", count=retried)
                    
            except Exception as e:
                logger.error("notifier_error", error=str(e))
            
            # Sleep
            for _ in range(self.interval):
                if not self._running:
                    break
                time.sleep(1)
        
        logger.info("notifier_stopped")


def main():
    setup_logging(service_name="notifier")
    logger.info("starting_notifier")
    runner = NotifierRunner()
    runner.run()


if __name__ == "__main__":
    main()
