"""
Wallet Feature Builder Service - Calculates wallet features.
"""

from datetime import date
from decimal import Decimal
from typing import Any, Optional

from libs.cursor_store import CursorStore
from libs.http_client import get_data_client, HttpClient
from libs.logging import get_logger, new_trace_id
from libs.time_utils import utc_now, parse_ts, days_ago
from libs.utils import to_decimal, load_config, get_config_value

from services.profit_wallet_extractor.client import ProfitWalletExtractorClient
from services.wallet_feature_builder.repo import WalletFeatureRepo
from services.wallet_feature_builder.calculators import (
    RoundTripRebuilder,
    PnlCalculator,
    Metrics13Calculator,
    HoldMetricsCalculator,
    CopytrapDetector,
)

logger = get_logger(__name__)


class WalletFeatureBuilderService:
    """
    Service for building wallet features.
    
    Calculates:
    - 13-dimension scoring metrics
    - Hold time statistics
    - Copytrap coefficient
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
        self.repo = WalletFeatureRepo()
        self.profit_wallet_client = ProfitWalletExtractorClient()
        self.cursor_store = CursorStore(
            service_name="wallet_feature_builder",
            safety_backfill_seconds=get_config_value(
                self.config, "cursor.safety_backfill_seconds", 300
            ),
        )
        
        # Initialize calculators with config
        scoring_config = get_config_value(self.config, "scoring", {})
        filter_config = get_config_value(self.config, "filters.hard_filter", {})
        copytrap_config = get_config_value(self.config, "copytrap", {})
        
        self.pnl_calc = PnlCalculator()
        self.metrics_13_calc = Metrics13Calculator(
            profit_7d_threshold=to_decimal(scoring_config.get("profit_7d_threshold", 50000)),
            profit_30d_threshold=to_decimal(scoring_config.get("profit_30d_threshold", 100000)),
            avg_profit_low=to_decimal(scoring_config.get("avg_profit_low", 300)),
            avg_profit_high=to_decimal(scoring_config.get("avg_profit_high", 2000)),
            roi_threshold=to_decimal(scoring_config.get("roi_threshold", 0.3)),
            min_trade_count=scoring_config.get("min_trade_count", 5),
            total_profit_low=to_decimal(scoring_config.get("total_profit_low", 10000)),
            total_profit_high=to_decimal(scoring_config.get("total_profit_high", 100000)),
        )
        self.hold_calc = HoldMetricsCalculator(
            flip_threshold_seconds=60,
            target_hold_seconds=scoring_config.get("target_hold_seconds", 3600),
            min_hold_for_filter_seconds=filter_config.get("min_median_hold_seconds", 300),
        )
        self.copytrap_detector = CopytrapDetector(
            sample_size=copytrap_config.get("sample_size", 50),
            time_window_seconds=copytrap_config.get("time_window_seconds", 60),
            size_tolerance_pct=copytrap_config.get("size_tolerance_pct", 0.05),
            small_amount_threshold=to_decimal(copytrap_config.get("small_amount_threshold", 50)),
            min_liquidity_threshold=to_decimal(copytrap_config.get("min_liquidity_threshold", 1000)),
        )
        self.roundtrip_rebuilder = RoundTripRebuilder()
    
    def fetch_wallet_activity(
        self,
        wallet_id: str,
        since_ts: Optional[Any] = None,
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        """
        Fetch wallet activity/trades from Data API.
        
        Args:
            wallet_id: Wallet address
            since_ts: Fetch activity after this time
            limit: Max results
        
        Returns:
            List of activity/trade dicts
        """
        params = {
            "user": wallet_id,
            "limit": limit,
        }
        
        if since_ts:
            ts = parse_ts(since_ts)
            if ts:
                params["startTs"] = int(ts.timestamp() * 1000)
        
        try:
            response = self.http_client.get("/activity", params=params)
            data = response.json()
            
            activities = data if isinstance(data, list) else data.get("data", [])
            
            logger.debug(
                "wallet_activity_fetched",
                wallet_id=wallet_id[:16] + "...",
                count=len(activities),
            )
            
            return activities
            
        except Exception as e:
            logger.error(
                "wallet_activity_fetch_error",
                wallet_id=wallet_id[:16] + "...",
                error=str(e),
            )
            return []
    
    def build_features_for_wallet(
        self,
        wallet_id: str,
        as_of_date: Optional[date] = None,
        pnl_records: Optional[list[dict]] = None,
    ) -> dict[str, Any]:
        """
        Build all features for a single wallet.
        
        Args:
            wallet_id: Wallet address
            as_of_date: Date for features
            pnl_records: Pre-loaded PnL records (optional)
        
        Returns:
            Feature dict
        """
        if as_of_date is None:
            as_of_date = utc_now().date()
        
        # Get PnL records if not provided
        if pnl_records is None:
            pnl_records = self.profit_wallet_client.get_wallet_pnls(
                wallet_id=wallet_id,
                lookback_days=90,
            )
        
        # Get cursor for this wallet
        _, since_ts = self.cursor_store.get_cursor_with_backfill(
            cursor_key=f"wallet:{wallet_id}",
            default_lookback_days=90,
        )
        
        # Fetch activity for hold time and copytrap
        activities = self.fetch_wallet_activity(
            wallet_id=wallet_id,
            since_ts=since_ts,
        )
        
        # Calculate window stats
        stats_7d = self.pnl_calc.calculate_window_stats(pnl_records, 7)
        stats_30d = self.pnl_calc.calculate_window_stats(pnl_records, 30)
        
        # Win rate
        win_rate_30d = self.pnl_calc.calculate_win_rate(pnl_records, 30)
        
        # Concentration
        concentration = self.pnl_calc.calculate_concentration(stats_30d.market_profits)
        
        # Total profit (top 30)
        total_profit = self.pnl_calc.calculate_total_profit(stats_30d.market_profits, 30)
        
        # Calculate 13-dimension metrics
        metrics_result = self.metrics_13_calc.calculate(
            win_rate_30d=win_rate_30d,
            profit_7d=stats_7d.profit,
            profit_30d=stats_30d.profit,
            buy_count_30d=stats_30d.buy_count,
            sell_count_30d=stats_30d.sell_count,
            total_buy_cost_30d=stats_30d.total_buy_cost,
            total_sell_revenue_30d=stats_30d.total_sell_revenue,
            total_profit=total_profit,
            total_profit_pos=concentration["total_profit_pos"],
            total_loss=concentration["total_loss"],
            profit_top1_ratio=concentration["profit_top1_ratio"],
            profit_top5_ratio=concentration["profit_top5_ratio"],
            profit_top10_ratio=concentration["profit_top10_ratio"],
            loss_top1_ratio=concentration["loss_top1_ratio"],
            loss_top5_ratio=concentration["loss_top5_ratio"],
            loss_top10_ratio=concentration["loss_top10_ratio"],
        )
        
        # Calculate hold metrics from activities
        round_trips = self.roundtrip_rebuilder.rebuild(activities, wallet_id)
        hold_metrics = self.hold_calc.calculate(round_trips)
        
        # Calculate copytrap
        copytrap_result = self.copytrap_detector.detect(activities, wallet_id)
        
        # Build feature dict
        features = {
            # Raw metrics
            "win_rate_30d": win_rate_30d,
            "profit_7d": stats_7d.profit,
            "profit_30d": stats_30d.profit,
            "buy_count_30d": stats_30d.buy_count,
            "sell_count_30d": stats_30d.sell_count,
            "total_buy_cost_30d": stats_30d.total_buy_cost,
            "total_sell_revenue_30d": stats_30d.total_sell_revenue,
            "markets_traded_30d": stats_30d.markets_traded,
            "avg_profit_per_buy": metrics_result.avg_profit_per_buy,
            "avg_profit_per_sell": metrics_result.avg_profit_per_sell,
            "roi_30d": self.pnl_calc.calculate_roi(stats_30d.profit, stats_30d.total_buy_cost),
            
            # Total profit
            "total_profit": total_profit,
            "total_profit_pos": concentration["total_profit_pos"],
            "total_loss": concentration["total_loss"],
            
            # Concentration
            "profit_top1_ratio": concentration["profit_top1_ratio"],
            "profit_top5_ratio": concentration["profit_top5_ratio"],
            "profit_top10_ratio": concentration["profit_top10_ratio"],
            "loss_top1_ratio": concentration["loss_top1_ratio"],
            "loss_top5_ratio": concentration["loss_top5_ratio"],
            "loss_top10_ratio": concentration["loss_top10_ratio"],
            
            # 13-dimension scores
            "score_1": metrics_result.score_1,
            "score_2": metrics_result.score_2,
            "score_3": metrics_result.score_3,
            "score_4": metrics_result.score_4,
            "score_5": metrics_result.score_5,
            "score_6": metrics_result.score_6,
            "score_7": metrics_result.score_7,
            "score_8": metrics_result.score_8,
            "score_9": metrics_result.score_9,
            "score_10": metrics_result.score_10,
            "score_11": metrics_result.score_11,
            "score_12": metrics_result.score_12,
            "score_13": metrics_result.score_13,
            
            # Bias correction values
            "score_2_log_fix": metrics_result.score_2_log_fix,
            "score_2_pct_fix": metrics_result.score_2_pct_fix,
            "score_3_log_fix": metrics_result.score_3_log_fix,
            "score_3_pct_fix": metrics_result.score_3_pct_fix,
            "score_7_log_fix": metrics_result.score_7_log_fix,
            "score_7_pct_fix": metrics_result.score_7_pct_fix,
            
            # Hold metrics
            "median_hold_time_30d": hold_metrics.median_hold_time_seconds,
            "avg_hold_time_30d": hold_metrics.avg_hold_time_seconds,
            "flip_rate_30d": hold_metrics.flip_rate,
            "hold_score": hold_metrics.hold_score,
            
            # Copytrap
            "copytrap_coeff": copytrap_result.copytrap_coeff,
            "copytrap_events": copytrap_result.copytrap_count,
        }
        
        # Update cursor
        if activities:
            latest_ts = max(
                parse_ts(a.get("timestamp") or a.get("createdAt"))
                for a in activities
                if parse_ts(a.get("timestamp") or a.get("createdAt"))
            )
            if latest_ts:
                self.cursor_store.set_cursor(
                    cursor_key=f"wallet:{wallet_id}",
                    cursor_ts=latest_ts,
                )
        
        return features
    
    def build_features_for_all_wallets(
        self,
        as_of_date: Optional[date] = None,
    ) -> dict[str, Any]:
        """
        Build features for all wallets in profit pool.
        
        Returns:
            Stats dict
        """
        new_trace_id()
        
        if as_of_date is None:
            as_of_date = utc_now().date()
        
        logger.info(
            "feature_building_start",
            as_of_date=as_of_date.isoformat(),
        )
        
        # Get wallets from profit pool
        wallet_ids = self.profit_wallet_client.get_wallet_ids(limit=5000)
        
        logger.info(
            "wallets_to_process",
            count=len(wallet_ids),
        )
        
        stats = {
            "total_wallets": len(wallet_ids),
            "processed": 0,
            "errors": 0,
        }
        
        for wallet_id in wallet_ids:
            try:
                features = self.build_features_for_wallet(
                    wallet_id=wallet_id,
                    as_of_date=as_of_date,
                )
                
                # Save to database
                self.repo.upsert_features(
                    wallet_id=wallet_id,
                    as_of_date=as_of_date,
                    features=features,
                )
                
                stats["processed"] += 1
                
            except Exception as e:
                logger.error(
                    "wallet_feature_error",
                    wallet_id=wallet_id[:16] + "...",
                    error=str(e),
                )
                stats["errors"] += 1
        
        logger.info(
            "feature_building_complete",
            **stats,
        )
        
        return stats
