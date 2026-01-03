"""
Signal Watcher Service

Monitors smart wallet trades and generates events:
- Polls wallet activity from Data API
- Filters for valid events (min amount, not suspicious)
- Writes to wallet_trade_events table
- Publishes to Redis stream for aggregation
"""

from services.signal_watcher.service import SignalWatcherService
from services.signal_watcher.client import SignalWatcherClient

__all__ = ["SignalWatcherService", "SignalWatcherClient"]
