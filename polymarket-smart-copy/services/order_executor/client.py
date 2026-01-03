"""
Order Executor Client - External interface.
"""

from typing import Any, Optional
from uuid import UUID

from services.order_executor.service import OrderExecutorService
from services.order_executor.repo import OrderRepo, PositionRepo


class OrderExecutorClient:
    """Client for order executor functionality."""
    
    def __init__(self, service: Optional[OrderExecutorService] = None):
        self._service = service
        self._order_repo = OrderRepo()
        self._position_repo = PositionRepo()
    
    @property
    def service(self) -> OrderExecutorService:
        if self._service is None:
            self._service = OrderExecutorService()
        return self._service
    
    def process_signal(self, signal_id: str) -> dict[str, Any]:
        """Process a signal and create order."""
        return self.service.process_signal(signal_id)
    
    def get_order(self, order_id: UUID) -> Optional[dict[str, Any]]:
        """Get order by ID."""
        order = self._order_repo.get_order(order_id)
        if order:
            return {
                "order_id": str(order.order_id),
                "client_order_id": order.client_order_id,
                "signal_id": order.signal_id,
                "market_id": order.market_id,
                "side": order.side,
                "status": order.status,
                "filled_size": float(order.filled_size),
                "is_dry_run": order.is_dry_run,
            }
        return None
    
    def get_orders_for_signal(self, signal_id: str) -> list[dict[str, Any]]:
        """Get orders for a signal."""
        orders = self._order_repo.get_orders_by_signal(signal_id)
        return [
            {
                "order_id": str(o.order_id),
                "status": o.status,
                "filled_size": float(o.filled_size),
            }
            for o in orders
        ]
    
    def get_open_positions(self) -> list[dict[str, Any]]:
        """Get all open positions."""
        positions = self._position_repo.get_all_open_positions()
        return [
            {
                "position_id": str(p.position_id),
                "market_id": p.market_id,
                "outcome_id": p.outcome_id,
                "net_size": float(p.net_size),
                "avg_entry_price": float(p.avg_entry_price),
                "realized_pnl": float(p.realized_pnl),
                "entry_ts": p.entry_ts,
            }
            for p in positions
        ]
    
    def get_position(
        self,
        market_id: str,
        outcome_id: Optional[str] = None,
    ) -> Optional[dict[str, Any]]:
        """Get position for market."""
        position = self._position_repo.get_position(market_id, outcome_id)
        if position:
            return {
                "position_id": str(position.position_id),
                "net_size": float(position.net_size),
                "avg_entry_price": float(position.avg_entry_price),
                "realized_pnl": float(position.realized_pnl),
                "unrealized_pnl": float(position.unrealized_pnl),
            }
        return None
    
    def place_exit_order(
        self,
        market_id: str,
        outcome_id: Optional[str],
        side: str,
        size: float,
        reason: str,
    ) -> dict[str, Any]:
        """
        Place an exit order.
        
        Used by exit_manager for closing positions.
        """
        from libs.idempotency import make_client_order_id
        from libs.time_utils import utc_now
        from libs.utils import to_decimal
        from services.order_executor.execution import OrderRequest
        
        # Generate unique client order ID for exit
        client_order_id = f"exit:{market_id}:{int(utc_now().timestamp())}"
        
        # Check idempotency
        existing = self._order_repo.get_order_by_client_id(client_order_id)
        if existing:
            return {"skipped": "exit order already exists"}
        
        request = OrderRequest(
            signal_id=f"exit_{reason}",
            market_id=market_id,
            outcome_id=outcome_id,
            side=side,
            size=to_decimal(size),
            notional=to_decimal(size) * to_decimal("0.5"),
            max_slippage_bps=100,  # Allow more slippage for exits
        )
        
        result = self.service.executor.execute_order(request)
        
        return {
            "success": result.success,
            "exchange_order_id": result.exchange_order_id,
            "error": result.error,
        }
