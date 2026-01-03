"""
Order Execution Logic

Handles order building, price protection, and execution.
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Optional

from libs.http_client import get_clob_client, HttpClient
from libs.logging import get_logger
from libs.utils import to_decimal

logger = get_logger(__name__)


@dataclass
class OrderRequest:
    """Order request details."""
    signal_id: str
    market_id: str
    outcome_id: Optional[str]
    side: str
    size: Decimal
    notional: Decimal
    max_slippage_bps: int = 50


@dataclass
class OrderResult:
    """Order execution result."""
    success: bool
    exchange_order_id: Optional[str] = None
    filled_size: Decimal = Decimal("0")
    avg_price: Decimal = Decimal("0")
    error: Optional[str] = None


class OrderExecutor:
    """
    Handles order execution logic.
    
    Supports:
    - Dry-run mode (no actual orders)
    - Price protection (slippage check)
    - Order book analysis
    """
    
    def __init__(
        self,
        dry_run: bool = True,
        http_client: Optional[HttpClient] = None,
    ):
        """
        Initialize executor.
        
        Args:
            dry_run: If True, simulate orders without placing
            http_client: HTTP client for CLOB API
        """
        self.dry_run = dry_run
        self.http_client = http_client or get_clob_client()
    
    def get_market_price(
        self,
        market_id: str,
        outcome_id: Optional[str],
        side: str,
    ) -> Optional[Decimal]:
        """
        Get current market price from order book.
        
        Args:
            market_id: Market identifier
            outcome_id: Outcome identifier
            side: BUY or SELL
        
        Returns:
            Best available price or None
        """
        try:
            params = {"market": market_id}
            if outcome_id:
                params["outcome"] = outcome_id
            
            response = self.http_client.get("/book", params=params)
            data = response.json()
            
            if side == "BUY":
                # Best ask (lowest sell price)
                asks = data.get("asks", [])
                if asks:
                    return to_decimal(asks[0].get("price", 0))
            else:
                # Best bid (highest buy price)
                bids = data.get("bids", [])
                if bids:
                    return to_decimal(bids[0].get("price", 0))
            
            return None
            
        except Exception as e:
            logger.error(
                "get_market_price_error",
                market_id=market_id,
                error=str(e),
            )
            return None
    
    def calculate_limit_price(
        self,
        market_price: Decimal,
        side: str,
        max_slippage_bps: int,
    ) -> Decimal:
        """
        Calculate limit price with slippage protection.
        
        Args:
            market_price: Current market price
            side: BUY or SELL
            max_slippage_bps: Max slippage in basis points
        
        Returns:
            Limit price
        """
        slippage = market_price * to_decimal(max_slippage_bps) / Decimal("10000")
        
        if side == "BUY":
            # Allow price to be slightly higher
            return market_price + slippage
        else:
            # Allow price to be slightly lower
            return market_price - slippage
    
    def validate_order(
        self,
        request: OrderRequest,
        limit_price: Decimal,
    ) -> tuple[bool, Optional[str]]:
        """
        Validate order before execution.
        
        Args:
            request: Order request
            limit_price: Calculated limit price
        
        Returns:
            Tuple of (is_valid, error_message)
        """
        # Check minimum size
        if request.size <= 0:
            return False, "size must be positive"
        
        # Check minimum notional
        if request.notional < Decimal("1"):
            return False, "notional too small"
        
        # Check price bounds
        if limit_price <= 0 or limit_price >= 1:
            return False, f"invalid limit price: {limit_price}"
        
        return True, None
    
    def execute_order(
        self,
        request: OrderRequest,
    ) -> OrderResult:
        """
        Execute an order.
        
        In dry-run mode, simulates execution without placing real orders.
        
        Args:
            request: Order request details
        
        Returns:
            OrderResult with execution details
        """
        # Get market price
        market_price = self.get_market_price(
            request.market_id,
            request.outcome_id,
            request.side,
        )
        
        if market_price is None:
            return OrderResult(
                success=False,
                error="could not get market price",
            )
        
        # Calculate limit price
        limit_price = self.calculate_limit_price(
            market_price,
            request.side,
            request.max_slippage_bps,
        )
        
        # Validate
        is_valid, error = self.validate_order(request, limit_price)
        if not is_valid:
            return OrderResult(
                success=False,
                error=error,
            )
        
        # Dry-run mode
        if self.dry_run:
            logger.info(
                "dry_run_order",
                signal_id=request.signal_id,
                market_id=request.market_id,
                side=request.side,
                size=str(request.size),
                limit_price=str(limit_price),
            )
            
            return OrderResult(
                success=True,
                exchange_order_id=f"dry_run_{request.signal_id}",
                filled_size=request.size,
                avg_price=market_price,
            )
        
        # Real execution
        try:
            order_payload = {
                "market": request.market_id,
                "outcome": request.outcome_id,
                "side": request.side,
                "size": str(request.size),
                "price": str(limit_price),
                "type": "LIMIT",
            }
            
            response = self.http_client.post("/order", json=order_payload)
            data = response.json()
            
            exchange_order_id = data.get("orderId") or data.get("id")
            
            logger.info(
                "order_placed",
                signal_id=request.signal_id,
                exchange_order_id=exchange_order_id,
            )
            
            return OrderResult(
                success=True,
                exchange_order_id=exchange_order_id,
            )
            
        except Exception as e:
            logger.error(
                "order_execution_error",
                signal_id=request.signal_id,
                error=str(e),
            )
            
            return OrderResult(
                success=False,
                error=str(e),
            )
    
    def check_order_status(
        self,
        exchange_order_id: str,
    ) -> dict[str, Any]:
        """
        Check order status from exchange.
        
        Args:
            exchange_order_id: Exchange order ID
        
        Returns:
            Status dict
        """
        if self.dry_run or exchange_order_id.startswith("dry_run_"):
            return {
                "status": "FILLED",
                "filled_size": Decimal("100"),
                "avg_price": Decimal("0.5"),
            }
        
        try:
            response = self.http_client.get(f"/order/{exchange_order_id}")
            data = response.json()
            
            return {
                "status": data.get("status", "UNKNOWN"),
                "filled_size": to_decimal(data.get("filledSize", 0)),
                "avg_price": to_decimal(data.get("avgPrice", 0)),
            }
            
        except Exception as e:
            logger.error(
                "order_status_check_error",
                exchange_order_id=exchange_order_id,
                error=str(e),
            )
            return {"status": "UNKNOWN", "error": str(e)}
