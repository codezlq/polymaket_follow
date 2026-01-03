"""
Signal Watcher Service - Monitors smart wallet trades.
"""

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Optional

from libs.cursor_store import CursorStore
from libs.http_client import get_data_client, HttpClient
from libs.idempotency import make_event_id
from libs.logging import get_logger, new_trace_id
from libs.redis_client import get_redis_client, RedisClient
from libs.time_utils import utc_now, parse_ts
from libs.utils import to_decimal, load_config, get_config_value

from services.smart_wallet_scorer.client import SmartWalletScorerClient
from services.signal_watcher.repo import SignalWatcherRepo

logger = get_logger(__name__)


class SignalWatcherService:
    """
    Service for monitoring smart wallet trades.
    
    Responsibilities:
    - Poll smart wallets for new trades
    - Filter events (min amount, copytrap detection)
    - Store valid events in database
    - Publish to Redis stream for aggregation
    """
    
    def __init__(
        self,
        config: Optional[dict] = None,
        http_client: Optional[HttpClient] = None,
        redis_client: Optional[RedisClient] = None,
    ):
        """
        Initialize service.
        
        Args:
            config: Configuration dict
            http_client: HTTP client for Data API
            redis_client: Redis client for stream publishing
        """
        self.config = config or load_config()
        self.http_client = http_client or get_data_client()
        self.redis = redis_client or get_redis_client()
        self.repo = SignalWatcherRepo()
        self.smart_wallet_client = SmartWalletScorerClient()
        self.cursor_store = CursorStore(
            service_name="signal_watcher",
            safety_backfill_seconds=get_config_value(
                self.config, "cursor.safety_backfill_seconds", 300
            ),
        )
        
        # Settings
        self.min_copy_amount = to_decimal(
            get_config_value(self.config, "strategy.execution.min_copy_amount", 20)
        )
        self.stream_name = get_config_value(
            self.config, "redis.streams.wallet_events", "stream:wallet_events"
        )
        
        # Copytrap detection settings
        self.copytrap_window_seconds = 60
        self.copytrap_size_tolerance = 0.05
    
    def fetch_wallet_trades(
        self,
        wallet_id: str,
        since_ts: Optional[datetime] = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """
        Fetch recent trades for a wallet.
        
        Args:
            wallet_id: Wallet address
            since_ts: Fetch trades after this time
            limit: Max results
        
        Returns:
            List of trade dicts
        """
        params = {
            "user": wallet_id,
            "limit": limit,
        }
        
        if since_ts:
            params["startTs"] = int(since_ts.timestamp() * 1000)
        
        try:
            response = self.http_client.get("/trades", params=params)
            data = response.json()
            
            trades = data if isinstance(data, list) else data.get("data", [])
            
            return trades
            
        except Exception as e:
            logger.error(
                "wallet_trades_fetch_error",
                wallet_id=wallet_id[:16] + "...",
                error=str(e),
            )
            return []
    
    def is_valid_event(
        self,
        trade: dict[str, Any],
        recent_trades: list[dict[str, Any]],
    ) -> tuple[bool, Optional[str]]:
        """
        Check if trade is valid for signal generation.
        
        Filters:
        - Minimum amount check
        - Copytrap detection (quick reversal)
        
        Args:
            trade: Trade dict
            recent_trades: Recent trades for context
        
        Returns:
            Tuple of (is_valid, suspicious_reason if invalid)
        """
        price = to_decimal(trade.get("price", 0))
        size = to_decimal(trade.get("size", 0))
        notional = price * size
        
        # Check minimum amount
        if notional < self.min_copy_amount:
            return False, f"notional < min_copy_amount: {notional} < {self.min_copy_amount}"
        
        # Check for quick reversal (copytrap pattern)
        trade_ts = parse_ts(trade.get("timestamp") or trade.get("createdAt"))
        trade_side = (trade.get("side") or "").upper()
        
        if trade_ts and trade_side:
            opposite_side = "SELL" if trade_side == "BUY" else "BUY"
            
            for other in recent_trades:
                if other.get("id") == trade.get("id"):
                    continue
                
                other_ts = parse_ts(other.get("timestamp") or other.get("createdAt"))
                other_side = (other.get("side") or "").upper()
                other_size = to_decimal(other.get("size", 0))
                
                if not other_ts or other_side != opposite_side:
                    continue
                
                time_diff = abs((trade_ts - other_ts).total_seconds())
                
                if time_diff <= self.copytrap_window_seconds:
                    # Check size similarity
                    if size > 0:
                        size_diff = abs(float(other_size - size) / float(size))
                        if size_diff <= self.copytrap_size_tolerance:
                            return False, f"quick_reversal: {time_diff}s, size_diff={size_diff:.2%}"
        
        return True, None
    
    def process_trade(
        self,
        trade: dict[str, Any],
        wallet_id: str,
        is_valid: bool,
        suspicious_reason: Optional[str],
    ) -> dict[str, Any]:
        """
        Process a trade into an event dict.
        
        Args:
            trade: Raw trade dict
            wallet_id: Wallet address
            is_valid: Whether trade passed validation
            suspicious_reason: Reason if suspicious
        
        Returns:
            Event dict ready for database
        """
        ts = parse_ts(trade.get("timestamp") or trade.get("createdAt")) or utc_now()
        side = (trade.get("side") or "BUY").upper()
        price = to_decimal(trade.get("price", 0))
        size = to_decimal(trade.get("size", 0))
        
        market_id = str(trade.get("market") or trade.get("conditionId") or "")
        outcome_id = str(trade.get("outcome") or trade.get("outcomeIndex") or "")
        tx_hash = trade.get("transactionHash") or trade.get("tx_hash")
        
        event_id = make_event_id(
            wallet_id=wallet_id,
            market_id=market_id,
            side=side,
            price=price,
            size=size,
            ts=ts,
            tx_hash=tx_hash,
        )
        
        return {
            "event_id": event_id,
            "wallet_id": wallet_id,
            "market_id": market_id,
            "outcome_id": outcome_id,
            "side": side,
            "price": price,
            "size": size,
            "notional": price * size,
            "ts": ts,
            "tx_hash": tx_hash,
            "is_suspicious": not is_valid,
            "suspicious_reason": suspicious_reason,
            "raw_data": trade,
        }
    
    def poll_wallet(
        self,
        wallet_id: str,
    ) -> int:
        """
        Poll a single wallet for new trades.
        
        Args:
            wallet_id: Wallet address
        
        Returns:
            Number of new events stored
        """
        # Get cursor
        _, since_ts = self.cursor_store.get_cursor_with_backfill(
            cursor_key=f"wallet:{wallet_id}",
            default_lookback_days=1,
        )
        
        # Fetch trades
        trades = self.fetch_wallet_trades(
            wallet_id=wallet_id,
            since_ts=since_ts,
        )
        
        if not trades:
            return 0
        
        # Process each trade
        events = []
        valid_events = []
        
        for trade in trades:
            is_valid, reason = self.is_valid_event(trade, trades)
            event = self.process_trade(trade, wallet_id, is_valid, reason)
            events.append(event)
            
            if is_valid:
                valid_events.append(event)
        
        # Store all events (including suspicious for auditing)
        new_count = self.repo.upsert_events_batch(events)
        
        # Publish valid events to stream
        for event in valid_events:
            try:
                self.redis.stream_add(
                    self.stream_name,
                    {
                        "event_id": event["event_id"],
                        "wallet_id": event["wallet_id"],
                        "market_id": event["market_id"],
                        "outcome_id": event["outcome_id"],
                        "side": event["side"],
                        "price": str(event["price"]),
                        "size": str(event["size"]),
                        "notional": str(event["notional"]),
                        "ts": event["ts"].isoformat(),
                    }
                )
            except Exception as e:
                logger.error(
                    "stream_publish_error",
                    event_id=event["event_id"],
                    error=str(e),
                )
        
        # Update cursor
        if trades:
            latest_ts = max(
                parse_ts(t.get("timestamp") or t.get("createdAt"))
                for t in trades
                if parse_ts(t.get("timestamp") or t.get("createdAt"))
            )
            if latest_ts:
                self.cursor_store.set_cursor(
                    cursor_key=f"wallet:{wallet_id}",
                    cursor_ts=latest_ts,
                )
        
        return new_count
    
    def poll_all_wallets(self) -> dict[str, Any]:
        """
        Poll all smart wallets for new trades.
        
        Returns:
            Stats dict
        """
        new_trace_id()
        
        # Get copyable smart wallets
        wallet_ids = self.smart_wallet_client.get_copyable_wallet_ids(limit=500)
        
        logger.info(
            "polling_smart_wallets",
            count=len(wallet_ids),
        )
        
        stats = {
            "wallets_polled": 0,
            "events_found": 0,
            "errors": 0,
        }
        
        for wallet_id in wallet_ids:
            try:
                count = self.poll_wallet(wallet_id)
                stats["wallets_polled"] += 1
                stats["events_found"] += count
            except Exception as e:
                logger.error(
                    "wallet_poll_error",
                    wallet_id=wallet_id[:16] + "...",
                    error=str(e),
                )
                stats["errors"] += 1
        
        if stats["events_found"] > 0:
            logger.info(
                "polling_complete",
                **stats,
            )
        
        return stats
