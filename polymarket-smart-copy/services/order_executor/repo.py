"""
Order Executor Repository - Database operations for orders, fills, positions.
"""

from datetime import datetime
from decimal import Decimal
from typing import Any, Optional
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert

from libs.db import get_session
from libs.logging import get_logger
from libs.models import Order, Fill, Position
from libs.time_utils import utc_now

logger = get_logger(__name__)


class OrderRepo:
    """Repository for order operations."""
    
    def create_order(self, order_data: dict[str, Any]) -> Optional[UUID]:
        """
        Create order with idempotency on client_order_id.
        
        Returns:
            Order ID if created, None if already exists
        """
        with get_session() as session:
            # Check idempotency
            existing = session.query(Order).filter(
                Order.client_order_id == order_data["client_order_id"]
            ).first()
            
            if existing:
                logger.debug(
                    "order_already_exists",
                    client_order_id=order_data["client_order_id"],
                )
                return None
            
            order = Order(**order_data)
            session.add(order)
            session.commit()
            
            logger.info(
                "order_created",
                order_id=str(order.order_id),
                client_order_id=order.client_order_id,
            )
            
            return order.order_id
    
    def get_order(self, order_id: UUID) -> Optional[Order]:
        """Get order by ID."""
        with get_session() as session:
            return session.query(Order).filter(
                Order.order_id == order_id
            ).first()
    
    def get_order_by_client_id(self, client_order_id: str) -> Optional[Order]:
        """Get order by client order ID."""
        with get_session() as session:
            return session.query(Order).filter(
                Order.client_order_id == client_order_id
            ).first()
    
    def get_orders_by_signal(self, signal_id: str) -> list[Order]:
        """Get orders for a signal."""
        with get_session() as session:
            return session.query(Order).filter(
                Order.signal_id == signal_id
            ).all()
    
    def update_order_status(
        self,
        order_id: UUID,
        status: str,
        exchange_order_id: Optional[str] = None,
        filled_size: Optional[Decimal] = None,
        avg_fill_price: Optional[Decimal] = None,
        error_message: Optional[str] = None,
    ) -> bool:
        """Update order status."""
        with get_session() as session:
            updates = {
                "status": status,
                "updated_at": utc_now(),
            }
            
            if exchange_order_id:
                updates["exchange_order_id"] = exchange_order_id
            if status == "PLACED":
                updates["placed_at"] = utc_now()
            if status == "FILLED":
                updates["filled_at"] = utc_now()
            if filled_size is not None:
                updates["filled_size"] = filled_size
            if avg_fill_price is not None:
                updates["avg_fill_price"] = avg_fill_price
            if error_message:
                updates["error_message"] = error_message
            
            result = session.query(Order).filter(
                Order.order_id == order_id
            ).update(updates)
            
            session.commit()
            return result > 0
    
    def get_pending_orders(self, limit: int = 100) -> list[Order]:
        """Get orders with pending status."""
        with get_session() as session:
            return session.query(Order).filter(
                Order.status.in_(["NEW", "PLACED", "PARTIAL"])
            ).limit(limit).all()


class FillRepo:
    """Repository for fill operations."""
    
    def create_fill(self, fill_data: dict[str, Any]) -> bool:
        """
        Create fill with idempotency on fill_id.
        
        Returns:
            True if created, False if exists
        """
        with get_session() as session:
            stmt = insert(Fill).values(**fill_data).on_conflict_do_nothing(
                index_elements=["fill_id"]
            )
            result = session.execute(stmt)
            session.commit()
            return result.rowcount > 0
    
    def get_fills_for_order(self, order_id: UUID) -> list[Fill]:
        """Get fills for an order."""
        with get_session() as session:
            return session.query(Fill).filter(
                Fill.order_id == order_id
            ).order_by(Fill.ts).all()


class PositionRepo:
    """Repository for position operations."""
    
    def upsert_position(
        self,
        market_id: str,
        outcome_id: Optional[str],
        size_delta: Decimal,
        price: Decimal,
        signal_id: Optional[str] = None,
    ) -> UUID:
        """
        Upsert position for market/outcome.
        
        Args:
            market_id: Market identifier
            outcome_id: Outcome identifier
            size_delta: Size change (positive for buy, negative for sell)
            price: Trade price
            signal_id: Associated signal ID
        
        Returns:
            Position ID
        """
        with get_session() as session:
            # Find existing position
            position = session.query(Position).filter(
                Position.market_id == market_id,
                Position.outcome_id == outcome_id,
                Position.status == "OPEN",
            ).first()
            
            if position:
                # Update existing
                old_size = position.net_size
                old_cost = position.total_cost
                
                new_size = old_size + size_delta
                
                if size_delta > 0:  # Buy
                    new_cost = old_cost + (size_delta * price)
                else:  # Sell
                    # Realize PnL
                    realized = abs(size_delta) * (price - position.avg_entry_price)
                    position.realized_pnl += realized
                    new_cost = old_cost * (new_size / old_size) if old_size != 0 else Decimal("0")
                
                position.net_size = new_size
                position.total_cost = new_cost
                position.avg_entry_price = new_cost / new_size if new_size != 0 else Decimal("0")
                position.last_signal_id = signal_id
                position.last_update_ts = utc_now()
                
                if abs(new_size) < Decimal("0.0001"):
                    position.status = "CLOSED"
                
                session.commit()
                return position.position_id
            else:
                # Create new
                position = Position(
                    market_id=market_id,
                    outcome_id=outcome_id,
                    net_size=size_delta,
                    avg_entry_price=price,
                    total_cost=abs(size_delta * price),
                    last_signal_id=signal_id,
                    entry_ts=utc_now(),
                    status="OPEN",
                )
                session.add(position)
                session.commit()
                return position.position_id
    
    def get_position(
        self,
        market_id: str,
        outcome_id: Optional[str] = None,
    ) -> Optional[Position]:
        """Get open position for market/outcome."""
        with get_session() as session:
            query = session.query(Position).filter(
                Position.market_id == market_id,
                Position.status == "OPEN",
            )
            
            if outcome_id:
                query = query.filter(Position.outcome_id == outcome_id)
            
            return query.first()
    
    def get_all_open_positions(self) -> list[Position]:
        """Get all open positions."""
        with get_session() as session:
            return session.query(Position).filter(
                Position.status == "OPEN"
            ).all()
    
    def close_position(self, position_id: UUID) -> bool:
        """Mark position as closed."""
        with get_session() as session:
            result = session.query(Position).filter(
                Position.position_id == position_id
            ).update({
                "status": "CLOSED",
                "net_size": Decimal("0"),
                "updated_at": utc_now(),
            })
            session.commit()
            return result > 0
