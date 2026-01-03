"""
Profit Wallet Extractor Service - Extracts profitable wallets from resolved markets.
"""

from datetime import datetime
from decimal import Decimal
from typing import Any, Optional

from libs.cursor_store import CursorStore
from libs.http_client import get_data_client, HttpClient
from libs.logging import get_logger, new_trace_id
from libs.time_utils import utc_now, parse_ts, days_ago
from libs.utils import to_decimal, load_config, get_config_value, safe_divide

from services.market_analyzer.client import MarketAnalyzerClient
from services.profit_wallet_extractor.repo import ProfitWalletRepo

logger = get_logger(__name__)


class ProfitWalletExtractorService:
    """
    Service for extracting profitable wallets from resolved markets.
    
    Responsibilities:
    - Fetch trades for resolved markets
    - Calculate wallet PnL per market
    - Build and maintain profit wallet pool
    """
    
    def __init__(
        self,
        config: Optional[dict] = None,
        http_client: Optional[HttpClient] = None,
    ):
        """
        Initialize service.
        
        Args:
            config: Configuration dict
            http_client: HTTP client for Data API
        """
        self.config = config or load_config()
        self.http_client = http_client or get_data_client()
        self.repo = ProfitWalletRepo()
        self.market_client = MarketAnalyzerClient()
        self.cursor_store = CursorStore(
            service_name="profit_wallet_extractor",
            safety_backfill_seconds=get_config_value(
                self.config, "cursor.safety_backfill_seconds", 300
            ),
        )
        
        # Settings
        self.lookback_days = get_config_value(
            self.config,
            "schedules.profit_wallet_extractor.resolved_lookback_days",
            90
        )
        self.recent_count = get_config_value(
            self.config,
            "schedules.profit_wallet_extractor.recent_resolved_count",
            10
        )
    
    def fetch_trades_for_market(
        self,
        market_id: str,
        limit: int = 1000,
        cursor: Optional[str] = None,
    ) -> tuple[list[dict[str, Any]], Optional[str]]:
        """
        Fetch trades for a market from Data API.
        
        Args:
            market_id: Market/condition ID
            limit: Max trades per request
            cursor: Pagination cursor
        
        Returns:
            Tuple of (trades list, next cursor)
        """
        params = {
            "market": market_id,
            "limit": limit,
        }
        
        if cursor:
            params["cursor"] = cursor
        
        try:
            response = self.http_client.get("/trades", params=params)
            data = response.json()
            
            trades = data if isinstance(data, list) else data.get("data", [])
            next_cursor = data.get("next_cursor") if isinstance(data, dict) else None
            
            logger.debug(
                "trades_fetched",
                market_id=market_id,
                count=len(trades),
                has_more=next_cursor is not None,
            )
            
            return trades, next_cursor
            
        except Exception as e:
            logger.error(
                "trade_fetch_error",
                market_id=market_id,
                error=str(e),
            )
            return [], None
    
    def fetch_all_trades_for_market(
        self,
        market_id: str,
        since_ts: Optional[datetime] = None,
    ) -> list[dict[str, Any]]:
        """
        Fetch all trades for a market with pagination.
        
        Args:
            market_id: Market/condition ID
            since_ts: Only fetch trades after this time
        
        Returns:
            List of all trades
        """
        all_trades = []
        cursor = None
        max_pages = 100
        
        for _ in range(max_pages):
            trades, cursor = self.fetch_trades_for_market(
                market_id=market_id,
                cursor=cursor,
            )
            
            if not trades:
                break
            
            # Filter by time if needed
            if since_ts:
                trades = [
                    t for t in trades
                    if parse_ts(t.get("timestamp") or t.get("createdAt")) >= since_ts
                ]
            
            all_trades.extend(trades)
            
            if not cursor:
                break
        
        logger.info(
            "all_trades_fetched",
            market_id=market_id,
            total=len(all_trades),
        )
        
        return all_trades
    
    def build_wallet_ledger(
        self,
        trades: list[dict[str, Any]],
    ) -> dict[str, dict[str, Any]]:
        """
        Build wallet ledger from trades.
        
        For each wallet, calculates:
        - buy_cost: Total cost of buys
        - sell_revenue: Total revenue from sells
        - net_position: Current position
        - buy_count, sell_count: Trade counts
        
        Args:
            trades: List of trade dicts
        
        Returns:
            Dict mapping wallet_id to ledger data
        """
        wallets: dict[str, dict[str, Any]] = {}
        
        for trade in trades:
            # Extract wallet - could be maker or taker
            maker = trade.get("maker")
            taker = trade.get("taker")
            
            # Process both sides
            for wallet_id, is_maker in [(maker, True), (taker, False)]:
                if not wallet_id:
                    continue
                
                if wallet_id not in wallets:
                    wallets[wallet_id] = {
                        "buy_cost": Decimal("0"),
                        "sell_revenue": Decimal("0"),
                        "net_position": Decimal("0"),
                        "buy_count": 0,
                        "sell_count": 0,
                        "first_trade_ts": None,
                        "last_trade_ts": None,
                    }
                
                ledger = wallets[wallet_id]
                
                # Parse trade data
                price = to_decimal(trade.get("price", 0))
                size = to_decimal(trade.get("size", 0))
                side = trade.get("side", "").upper()
                
                # Determine effective side for this wallet
                # Maker side is the order side, taker is the opposite
                if is_maker:
                    wallet_side = side
                else:
                    wallet_side = "SELL" if side == "BUY" else "BUY"
                
                notional = price * size
                
                if wallet_side == "BUY":
                    ledger["buy_cost"] += notional
                    ledger["net_position"] += size
                    ledger["buy_count"] += 1
                else:  # SELL
                    ledger["sell_revenue"] += notional
                    ledger["net_position"] -= size
                    ledger["sell_count"] += 1
                
                # Track timestamps
                ts = parse_ts(trade.get("timestamp") or trade.get("createdAt"))
                if ts:
                    if ledger["first_trade_ts"] is None or ts < ledger["first_trade_ts"]:
                        ledger["first_trade_ts"] = ts
                    if ledger["last_trade_ts"] is None or ts > ledger["last_trade_ts"]:
                        ledger["last_trade_ts"] = ts
        
        return wallets
    
    def calculate_market_pnl(
        self,
        wallets: dict[str, dict[str, Any]],
        resolution: Optional[str] = None,
        resolution_price: Decimal = Decimal("0"),
    ) -> list[dict[str, Any]]:
        """
        Calculate PnL for each wallet in a resolved market.
        
        PnL = sell_revenue - buy_cost + (net_position * resolution_price)
        
        Args:
            wallets: Wallet ledger dict
            resolution: Market resolution (YES/NO)
            resolution_price: Final price (1 for YES winner, 0 for NO)
        
        Returns:
            List of PnL records
        """
        # Determine resolution price if not provided
        if resolution and resolution_price == 0:
            if resolution.upper() == "YES":
                resolution_price = Decimal("1")
            elif resolution.upper() == "NO":
                resolution_price = Decimal("0")
        
        pnl_records = []
        
        for wallet_id, ledger in wallets.items():
            # Calculate payout from remaining position
            payout = ledger["net_position"] * resolution_price
            
            # PnL = sells + payout - buys
            pnl = (
                ledger["sell_revenue"] + 
                payout - 
                ledger["buy_cost"]
            )
            
            # ROI
            roi = safe_divide(pnl, ledger["buy_cost"])
            
            pnl_records.append({
                "wallet_id": wallet_id,
                "pnl": pnl,
                "roi": roi,
                "buy_cost": ledger["buy_cost"],
                "sell_revenue": ledger["sell_revenue"],
                "net_position": ledger["net_position"],
                "payout": payout,
                "pnl_method": "calculated" if resolution else "estimated",
                "buy_count": ledger["buy_count"],
                "sell_count": ledger["sell_count"],
                "first_trade_ts": ledger["first_trade_ts"],
                "last_trade_ts": ledger["last_trade_ts"],
            })
        
        return pnl_records
    
    def process_market(
        self,
        market_id: str,
        resolution: Optional[str] = None,
    ) -> int:
        """
        Process a single market to extract wallet PnLs.
        
        Args:
            market_id: Market identifier
            resolution: Market resolution
        
        Returns:
            Number of wallet PnLs extracted
        """
        # Get cursor for this market
        _, since_ts = self.cursor_store.get_cursor_with_backfill(
            cursor_key=f"market:{market_id}",
            default_lookback_days=365,
        )
        
        # Fetch trades
        trades = self.fetch_all_trades_for_market(
            market_id=market_id,
            since_ts=since_ts,
        )
        
        if not trades:
            logger.info("no_trades_for_market", market_id=market_id)
            return 0
        
        # Build wallet ledger
        wallets = self.build_wallet_ledger(trades)
        
        # Calculate PnL
        pnl_records = self.calculate_market_pnl(
            wallets=wallets,
            resolution=resolution,
        )
        
        # Add market_id to each record and upsert
        for record in pnl_records:
            record["market_id"] = market_id
        
        count = self.repo.upsert_wallet_market_pnls(pnl_records)
        
        # Update cursor
        if trades:
            latest_ts = max(
                parse_ts(t.get("timestamp") or t.get("createdAt"))
                for t in trades
                if parse_ts(t.get("timestamp") or t.get("createdAt"))
            )
            if latest_ts:
                self.cursor_store.set_cursor(
                    cursor_key=f"market:{market_id}",
                    cursor_ts=latest_ts,
                )
        
        logger.info(
            "market_processed",
            market_id=market_id,
            wallet_count=count,
        )
        
        return count
    
    def process_resolved_markets(self) -> dict[str, Any]:
        """
        Process all resolved markets to extract profit wallets.
        
        Returns:
            Processing stats
        """
        new_trace_id()
        
        logger.info(
            "profit_extraction_start",
            lookback_days=self.lookback_days,
            recent_count=self.recent_count,
        )
        
        # Get resolved markets
        recent_markets = self.market_client.get_recent_resolved(
            n=self.recent_count,
            lookback_days=self.lookback_days,
        )
        
        all_markets = self.market_client.get_all_resolved(
            lookback_days=self.lookback_days,
        )
        
        # Combine and dedupe
        market_ids = set()
        markets_to_process = []
        
        for m in recent_markets + all_markets:
            if m.market_id not in market_ids:
                market_ids.add(m.market_id)
                markets_to_process.append(m)
        
        logger.info(
            "markets_to_process",
            total=len(markets_to_process),
        )
        
        # Process each market
        stats = {
            "markets_processed": 0,
            "wallets_extracted": 0,
            "errors": 0,
        }
        
        for market in markets_to_process:
            try:
                count = self.process_market(
                    market_id=market.market_id,
                    resolution=market.resolution,
                )
                stats["markets_processed"] += 1
                stats["wallets_extracted"] += count
            except Exception as e:
                logger.error(
                    "market_processing_error",
                    market_id=market.market_id,
                    error=str(e),
                )
                stats["errors"] += 1
        
        # Refresh profit wallet pool
        pool_count = self.repo.refresh_profit_wallet_pool()
        stats["pool_size"] = pool_count
        
        logger.info(
            "profit_extraction_complete",
            **stats,
        )
        
        return stats
