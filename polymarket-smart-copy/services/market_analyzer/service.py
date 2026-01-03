"""
Market Analyzer Service - Fetches and analyzes markets from Gamma API.
"""

import math
from datetime import datetime
from decimal import Decimal
from typing import Any, Optional

from libs.cursor_store import CursorStore
from libs.http_client import get_gamma_client, HttpClient
from libs.logging import get_logger, new_trace_id
from libs.schemas import MarketDTO, MarketStatus
from libs.time_utils import utc_now, parse_ts, days_ago
from libs.utils import to_decimal, load_config, get_config_value

from services.market_analyzer.repo import MarketRepo

logger = get_logger(__name__)


class MarketAnalyzerService:
    """
    Service for analyzing Polymarket markets.
    
    Responsibilities:
    - Fetch markets from Gamma API
    - Compute hot_score for ranking
    - Store markets in database
    - Provide access to resolved and active markets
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
            http_client: HTTP client for Gamma API
        """
        self.config = config or load_config()
        self.http_client = http_client or get_gamma_client()
        self.repo = MarketRepo()
        self.cursor_store = CursorStore(
            service_name="market_analyzer",
            safety_backfill_seconds=get_config_value(
                self.config, "cursor.safety_backfill_seconds", 300
            ),
        )
        
        # Category to analyze
        self.category = get_config_value(self.config, "strategy.category", "CRYPTO")
        
        # Hot score weights (configurable)
        self.hot_score_weights = {
            "volume_24h": 0.3,
            "liquidity": 0.25,
            "trader_count": 0.2,
            "recency": 0.15,
            "spread_inv": 0.1,
        }
    
    def fetch_markets(
        self,
        category: Optional[str] = None,
        status: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """
        Fetch markets from Gamma API.
        
        Args:
            category: Category filter (e.g., "crypto")
            status: Status filter (active/resolved/closed)
            limit: Max results per page
            offset: Pagination offset
        
        Returns:
            List of market dicts
        """
        params = {
            "limit": limit,
            "offset": offset,
        }
        
        if category:
            params["tag"] = category.lower()
        
        if status:
            if status == "resolved":
                params["closed"] = "true"
            elif status == "active":
                params["active"] = "true"
        
        try:
            response = self.http_client.get("/markets", params=params)
            data = response.json()
            
            logger.info(
                "markets_fetched",
                count=len(data) if isinstance(data, list) else 0,
                category=category,
                status=status,
            )
            
            return data if isinstance(data, list) else []
            
        except Exception as e:
            logger.error(
                "market_fetch_error",
                error=str(e),
                category=category,
            )
            return []
    
    def fetch_all_markets(
        self,
        category: Optional[str] = None,
        status: Optional[str] = None,
        max_pages: int = 50,
    ) -> list[dict[str, Any]]:
        """
        Fetch all markets with pagination.
        
        Args:
            category: Category filter
            status: Status filter
            max_pages: Max pages to fetch
        
        Returns:
            List of all market dicts
        """
        all_markets = []
        limit = 100
        
        for page in range(max_pages):
            offset = page * limit
            markets = self.fetch_markets(
                category=category,
                status=status,
                limit=limit,
                offset=offset,
            )
            
            if not markets:
                break
            
            all_markets.extend(markets)
            
            if len(markets) < limit:
                break
        
        logger.info(
            "all_markets_fetched",
            total=len(all_markets),
            category=category,
            status=status,
        )
        
        return all_markets
    
    def compute_hot_score(self, market: dict[str, Any]) -> Decimal:
        """
        Compute hot score for market ranking.
        
        Formula:
        hot_score = w1*log(volume_24h+1) + w2*log(liquidity+1) + 
                    w3*trader_count + w4*recency + w5*(1/spread)
        
        Args:
            market: Market data dict
        
        Returns:
            Hot score as Decimal
        """
        weights = self.hot_score_weights
        
        # Extract metrics with defaults
        volume_24h = to_decimal(market.get("volume24hr", 0))
        liquidity = to_decimal(market.get("liquidity", 0))
        spread = to_decimal(market.get("spread", 0.1))
        
        # Trader count from outcomes or default
        outcomes = market.get("outcomes", [])
        trader_count = 0
        if isinstance(outcomes, list):
            for outcome in outcomes:
                if isinstance(outcome, dict):
                    trader_count += outcome.get("traderCount", 0)
        
        # Recency factor based on end time
        end_time_str = market.get("endDate") or market.get("end_date_iso")
        recency = Decimal("0.5")
        if end_time_str:
            end_time = parse_ts(end_time_str)
            if end_time:
                days_until = (end_time - utc_now()).days
                if 0 < days_until < 7:
                    recency = Decimal("1.0")
                elif 7 <= days_until < 30:
                    recency = Decimal("0.7")
                elif days_until >= 30:
                    recency = Decimal("0.3")
        
        # Compute score components
        vol_score = Decimal(str(math.log(float(volume_24h) + 1)))
        liq_score = Decimal(str(math.log(float(liquidity) + 1)))
        trader_score = Decimal(str(min(trader_count, 1000) / 100))
        spread_inv = Decimal("1") / max(spread, Decimal("0.01"))
        
        # Weighted sum
        hot_score = (
            to_decimal(weights["volume_24h"]) * vol_score +
            to_decimal(weights["liquidity"]) * liq_score +
            to_decimal(weights["trader_count"]) * trader_score +
            to_decimal(weights["recency"]) * recency +
            to_decimal(weights["spread_inv"]) * min(spread_inv, Decimal("10"))
        )
        
        return hot_score
    
    def parse_market(self, raw: dict[str, Any]) -> dict[str, Any]:
        """
        Parse raw API response to database format.
        
        Args:
            raw: Raw market data from API
        
        Returns:
            Parsed market dict for database
        """
        # Determine status
        status = "active"
        if raw.get("closed"):
            status = "closed"
        if raw.get("resolved"):
            status = "resolved"
        
        # Extract outcomes
        outcomes = []
        raw_outcomes = raw.get("outcomes", [])
        if isinstance(raw_outcomes, list):
            for i, o in enumerate(raw_outcomes):
                if isinstance(o, str):
                    outcomes.append({
                        "outcome_id": str(i),
                        "name": o,
                        "price": Decimal("0.5"),
                    })
                elif isinstance(o, dict):
                    outcomes.append({
                        "outcome_id": str(o.get("id", i)),
                        "name": o.get("name", o.get("title", "")),
                        "price": to_decimal(o.get("price", 0.5)),
                    })
        
        # Parse timestamps
        start_time = parse_ts(raw.get("startDate") or raw.get("start_date_iso"))
        end_time = parse_ts(raw.get("endDate") or raw.get("end_date_iso"))
        resolve_time = parse_ts(raw.get("resolvedAt") or raw.get("resolved_at"))
        
        return {
            "market_id": raw.get("id") or raw.get("conditionId") or raw.get("condition_id"),
            "condition_id": raw.get("conditionId") or raw.get("condition_id"),
            "slug": raw.get("slug", ""),
            "question": raw.get("question") or raw.get("title", ""),
            "category": raw.get("category") or self.category,
            "status": status,
            "start_time": start_time,
            "end_time": end_time,
            "resolve_time": resolve_time,
            "resolution": raw.get("resolution"),
            "hot_score": self.compute_hot_score(raw),
            "volume_24h": to_decimal(raw.get("volume24hr", 0)),
            "total_volume": to_decimal(raw.get("volume", 0)),
            "liquidity": to_decimal(raw.get("liquidity", 0)),
            "spread": to_decimal(raw.get("spread", 0)),
            "trader_count": sum(
                o.get("traderCount", 0) for o in raw.get("outcomes", [])
                if isinstance(o, dict)
            ),
            "outcomes": outcomes,
            "raw_data": raw,
            "updated_at": utc_now(),
        }
    
    def sync_markets(
        self,
        category: Optional[str] = None,
        status: Optional[str] = None,
    ) -> int:
        """
        Sync markets from API to database.
        
        Args:
            category: Category filter
            status: Status filter
        
        Returns:
            Number of markets synced
        """
        new_trace_id()
        category = category or self.category
        
        logger.info(
            "market_sync_start",
            category=category,
            status=status,
        )
        
        # Get cursor for incremental sync
        _, safe_ts = self.cursor_store.get_cursor_with_backfill(
            cursor_key=f"{category}_{status or 'all'}",
            default_lookback_days=90,
        )
        
        # Fetch markets
        raw_markets = self.fetch_all_markets(
            category=category,
            status=status,
        )
        
        if not raw_markets:
            logger.info("market_sync_empty", category=category)
            return 0
        
        # Parse and upsert
        parsed_markets = [self.parse_market(m) for m in raw_markets]
        count = self.repo.upsert_markets(parsed_markets)
        
        # Update cursor
        self.cursor_store.set_cursor(
            cursor_key=f"{category}_{status or 'all'}",
            cursor_ts=utc_now(),
        )
        
        logger.info(
            "market_sync_complete",
            category=category,
            status=status,
            count=count,
        )
        
        return count
    
    def sync_active_markets(self) -> int:
        """Sync active markets for the configured category."""
        return self.sync_markets(category=self.category, status="active")
    
    def sync_resolved_markets(self) -> int:
        """Sync resolved markets for the configured category."""
        return self.sync_markets(category=self.category, status="resolved")
    
    def get_recent_resolved(
        self,
        n: int = 10,
        lookback_days: int = 90,
    ) -> list[MarketDTO]:
        """
        Get recently resolved markets.
        
        Args:
            n: Number of markets
            lookback_days: Days to look back
        
        Returns:
            List of MarketDTO objects
        """
        markets = self.repo.get_recent_resolved(
            n=n,
            lookback_days=lookback_days,
            category=self.category,
        )
        
        return [MarketDTO.model_validate(m) for m in markets]
    
    def get_hot_active(self, top_k: int = 50) -> list[MarketDTO]:
        """
        Get top active markets by hot score.
        
        Args:
            top_k: Number of top markets
        
        Returns:
            List of MarketDTO objects
        """
        markets = self.repo.get_hot_active(
            top_k=top_k,
            category=self.category,
        )
        
        return [MarketDTO.model_validate(m) for m in markets]
