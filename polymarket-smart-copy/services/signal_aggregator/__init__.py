"""
Signal Aggregator Service

Aggregates wallet events into copy signals:
- N-of-M within Δt threshold (default 5-of-M in 10min)
- Wallet cluster deduplication
- Publishes signals to Redis stream for execution
"""

from services.signal_aggregator.service import SignalAggregatorService
from services.signal_aggregator.client import SignalAggregatorClient

__all__ = ["SignalAggregatorService", "SignalAggregatorClient"]
