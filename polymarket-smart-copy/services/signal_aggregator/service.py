"""
Signal Aggregator Service - Aggregates events into signals.
"""

from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Optional

from libs.idempotency import make_signal_id
from libs.logging import get_logger, new_trace_id
from libs.redis_client import get_redis_client, RedisClient
from libs.time_utils import utc_now, window_start, minutes_ago
from libs.utils import to_decimal, load_config, get_config_value

from services.signal_watcher.repo import SignalWatcherRepo
from services.smart_wallet_scorer.client import SmartWalletScorerClient
from services.signal_aggregator.repo import SignalRepo

logger = get_logger(__name__)


class SignalAggregatorService:
    """
    Service for aggregating wallet events into copy signals.
    
    Implements N-of-M within Δt signal generation:
    - Groups events by (market_id, outcome_id, side)
    - Triggers when N unique wallets trade within window
    - Deduplicates wallet clusters (anti-sybil)
    """
    
    def __init__(
        self,
        config: Optional[dict] = None,
        redis_client: Optional[RedisClient] = None,
    ):
        """
        Initialize service.
        
        Args:
            config: Configuration dict
            redis_client: Redis client for stream operations
        """
        self.config = config or load_config()
        self.redis = redis_client or get_redis_client()
        self.repo = SignalRepo()
        self.event_repo = SignalWatcherRepo()
        self.smart_wallet_client = SmartWalletScorerClient()
        
        # Signal settings
        self.window_seconds = get_config_value(
            self.config, "strategy.signal.window_seconds", 600
        )
        self.threshold_n = get_config_value(
            self.config, "strategy.signal.threshold_n", 5
        )
        self.cluster_dedup = get_config_value(
            self.config, "strategy.signal.cluster_dedup", True
        )
        
        # Sizing
        self.sizing_mode = get_config_value(
            self.config, "strategy.sizing.mode", "fixed"
        )
        self.fixed_notional = to_decimal(
            get_config_value(self.config, "strategy.sizing.fixed_notional", 100)
        )
        
        # Stream names
        self.input_stream = get_config_value(
            self.config, "redis.streams.wallet_events", "stream:wallet_events"
        )
        self.output_stream = get_config_value(
            self.config, "redis.streams.signals", "stream:signals"
        )
    
    def dedupe_wallet_cluster(
        self,
        events: list[dict[str, Any]],
    ) -> tuple[list[str], dict[str, list[str]]]:
        """
        Deduplicate wallet clusters (anti-sybil).
        
        Heuristic: If multiple wallets trade same direction at same second
        with same price/size, count as one.
        
        Args:
            events: List of event dicts
        
        Returns:
            Tuple of (deduped wallet IDs, cluster mapping)
        """
        if not self.cluster_dedup or not events:
            return [e["wallet_id"] for e in events], {}
        
        # Group by (timestamp_second, price, size)
        clusters: dict[tuple, list[str]] = defaultdict(list)
        
        for event in events:
            ts = event.get("ts")
            if isinstance(ts, datetime):
                ts_second = ts.replace(microsecond=0)
            else:
                ts_second = ts
            
            key = (
                str(ts_second),
                str(event.get("price", "")),
                str(event.get("size", "")),
            )
            clusters[key].append(event["wallet_id"])
        
        # Keep only one wallet per cluster
        deduped = []
        cluster_map = {}
        
        for key, wallet_ids in clusters.items():
            representative = wallet_ids[0]
            deduped.append(representative)
            
            if len(wallet_ids) > 1:
                cluster_map[representative] = wallet_ids
        
        return deduped, cluster_map
    
    def calculate_suggested_notional(
        self,
        wallet_ids: list[str],
    ) -> Decimal:
        """
        Calculate suggested notional for signal.
        
        Args:
            wallet_ids: Participating wallet IDs
        
        Returns:
            Suggested notional in USDC
        """
        if self.sizing_mode == "fixed":
            return self.fixed_notional
        
        elif self.sizing_mode == "weighted":
            # Get average smart score
            total_score = Decimal("0")
            count = 0
            
            for wallet_id in wallet_ids:
                score_data = self.smart_wallet_client.get_wallet_score(wallet_id)
                if score_data:
                    total_score += to_decimal(score_data.get("smart_score", 0))
                    count += 1
            
            avg_score = total_score / max(count, 1)
            base = to_decimal(
                get_config_value(self.config, "strategy.sizing.weighted_base", 50)
            )
            
            return base * (Decimal("1") + avg_score / Decimal("10"))
        
        return self.fixed_notional
    
    def aggregate_events(
        self,
        window_end: Optional[datetime] = None,
    ) -> list[dict[str, Any]]:
        """
        Aggregate events into signals.
        
        Args:
            window_end: End of aggregation window (defaults to now)
        
        Returns:
            List of generated signal dicts
        """
        if window_end is None:
            window_end = utc_now()
        
        window_start_ts = window_end - timedelta(seconds=self.window_seconds)
        
        # Get all events in window
        events = self.event_repo.get_recent_events(
            since_ts=window_start_ts,
            limit=10000,
            exclude_suspicious=True,
        )
        
        if not events:
            return []
        
        # Group by signal key
        groups: dict[tuple, list[dict]] = defaultdict(list)
        
        for event in events:
            key = (
                event.market_id,
                event.outcome_id,
                event.side,
            )
            groups[key].append({
                "event_id": event.event_id,
                "wallet_id": event.wallet_id,
                "ts": event.ts,
                "price": float(event.price),
                "size": float(event.size),
                "notional": float(event.notional),
            })
        
        # Check threshold for each group
        signals = []
        
        for (market_id, outcome_id, side), group_events in groups.items():
            # Dedupe wallet clusters
            deduped_wallets, clusters = self.dedupe_wallet_cluster(group_events)
            
            # Check threshold
            if len(deduped_wallets) < self.threshold_n:
                continue
            
            # Generate signal
            signal_id = make_signal_id(
                market_id=market_id,
                outcome_id=outcome_id,
                side=side,
                window_start_ts=window_start_ts,
                wallet_ids=deduped_wallets,
            )
            
            # Check if signal already exists
            existing = self.repo.get_signal(signal_id)
            if existing:
                continue
            
            # Calculate suggested notional
            suggested_notional = self.calculate_suggested_notional(deduped_wallets)
            
            # Get average smart score
            avg_score = Decimal("0")
            for wallet_id in deduped_wallets[:10]:
                score_data = self.smart_wallet_client.get_wallet_score(wallet_id)
                if score_data:
                    avg_score += to_decimal(score_data.get("smart_score", 0))
            avg_score = avg_score / len(deduped_wallets[:10])
            
            signal_data = {
                "signal_id": signal_id,
                "market_id": market_id,
                "outcome_id": outcome_id,
                "side": side,
                "window_start_ts": window_start_ts,
                "window_end_ts": window_end,
                "threshold_n": self.threshold_n,
                "wallet_ids": [e["wallet_id"] for e in group_events],
                "wallet_ids_dedup": deduped_wallets,
                "wallet_clusters": clusters if clusters else None,
                "avg_smart_score": avg_score,
                "suggested_notional": suggested_notional,
                "status": "NEW",
            }
            
            signals.append(signal_data)
        
        return signals
    
    def process_signals(self) -> dict[str, Any]:
        """
        Process and store new signals.
        
        Returns:
            Stats dict
        """
        new_trace_id()
        
        signals = self.aggregate_events()
        
        stats = {
            "signals_generated": 0,
            "signals_stored": 0,
            "signals_published": 0,
        }
        
        for signal_data in signals:
            stats["signals_generated"] += 1
            
            # Store signal
            if self.repo.upsert_signal(signal_data):
                stats["signals_stored"] += 1
                
                # Publish to stream
                try:
                    self.redis.stream_add(
                        self.output_stream,
                        {
                            "signal_id": signal_data["signal_id"],
                            "market_id": signal_data["market_id"],
                            "outcome_id": signal_data["outcome_id"] or "",
                            "side": signal_data["side"],
                            "threshold_n": str(signal_data["threshold_n"]),
                            "wallet_count": str(len(signal_data["wallet_ids_dedup"])),
                            "suggested_notional": str(signal_data["suggested_notional"]),
                        }
                    )
                    stats["signals_published"] += 1
                    
                    logger.info(
                        "signal_generated",
                        signal_id=signal_data["signal_id"],
                        market_id=signal_data["market_id"],
                        side=signal_data["side"],
                        wallet_count=len(signal_data["wallet_ids_dedup"]),
                    )
                    
                except Exception as e:
                    logger.error(
                        "signal_publish_error",
                        signal_id=signal_data["signal_id"],
                        error=str(e),
                    )
        
        # Expire old signals
        expire_before = minutes_ago(30)
        expired = self.repo.expire_old_signals(expire_before)
        stats["signals_expired"] = expired
        
        return stats
