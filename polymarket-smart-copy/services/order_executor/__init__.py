"""
Order Executor Service

Executes copy trades from signals:
- Consumes signals from Redis stream
- Calculates order size (fixed/weighted/risk_budget)
- Places orders with price protection
- Tracks order status and fills
- Supports dry-run mode for testing
"""

from services.order_executor.service import OrderExecutorService
from services.order_executor.client import OrderExecutorClient

__all__ = ["OrderExecutorService", "OrderExecutorClient"]
