"""
PnL Reporter Service - Generates PnL reports.
"""

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Optional

from libs.logging import get_logger, new_trace_id
from libs.time_utils import utc_now, days_ago
from libs.utils import load_config, get_config_value

from services.pnl_reporter.repo import PnlRepo

logger = get_logger(__name__)


class PnlReporterService:
    """
    Service for PnL reporting.
    
    Generates:
    - Hourly snapshots
    - Daily reports
    - Attribution by signal/market
    """
    
    def __init__(self, config: Optional[dict] = None):
        """
        Initialize service.
        
        Args:
            config: Configuration dict
        """
        self.config = config or load_config()
        self.repo = PnlRepo()
    
    def create_snapshot(self) -> dict[str, Any]:
        """
        Create PnL snapshot at current time.
        
        Returns:
            Snapshot data
        """
        new_trace_id()
        
        now = utc_now()
        
        # Get aggregated stats
        stats = self.repo.get_aggregated_stats()
        
        # Get breakdowns
        by_market = self.repo.get_pnl_by_market()
        by_signal = self.repo.get_pnl_by_signal()
        
        # Calculate win/loss
        win_count = sum(1 for m in by_market.values() if m["realized_pnl"] > 0)
        loss_count = sum(1 for m in by_market.values() if m["realized_pnl"] < 0)
        total_trades = win_count + loss_count
        win_rate = win_count / total_trades if total_trades > 0 else 0
        
        snapshot = {
            "as_of_ts": now,
            "equity": Decimal(str(stats["total_pnl"])),
            "realized_pnl": Decimal(str(stats["realized_pnl"])),
            "unrealized_pnl": Decimal(str(stats["unrealized_pnl"])),
            "total_pnl": Decimal(str(stats["total_pnl"])),
            "position_count": stats["position_count"],
            "signal_count": stats["signal_count"],
            "order_count": stats["order_count"],
            "fill_count": stats["fill_count"],
            "win_count": win_count,
            "loss_count": loss_count,
            "win_rate": Decimal(str(win_rate)),
            "by_market": by_market,
            "by_signal": by_signal,
        }
        
        self.repo.create_snapshot(snapshot)
        
        logger.info(
            "pnl_snapshot_created",
            realized_pnl=stats["realized_pnl"],
            unrealized_pnl=stats["unrealized_pnl"],
            total_pnl=stats["total_pnl"],
            position_count=stats["position_count"],
        )
        
        return snapshot
    
    def generate_daily_report(
        self,
        as_of_date: Optional[datetime] = None,
    ) -> dict[str, Any]:
        """
        Generate daily report.
        
        Args:
            as_of_date: Date for report
        
        Returns:
            Report data
        """
        new_trace_id()
        
        if as_of_date is None:
            as_of_date = utc_now()
        
        day_start = as_of_date.replace(hour=0, minute=0, second=0, microsecond=0)
        day_end = day_start + timedelta(days=1)
        
        # Get today's stats
        stats = self.repo.get_aggregated_stats(since_ts=day_start)
        
        # Get yesterday for comparison
        yesterday_start = day_start - timedelta(days=1)
        yesterday_stats = self.repo.get_aggregated_stats(since_ts=yesterday_start)
        
        # Get snapshots for the day
        snapshots = self.repo.get_snapshots(since_ts=day_start)
        
        # Calculate daily change
        if snapshots:
            first_snapshot = snapshots[-1] if snapshots else None
            last_snapshot = snapshots[0] if snapshots else None
            
            if first_snapshot and last_snapshot:
                daily_pnl_change = float(last_snapshot.total_pnl) - float(first_snapshot.total_pnl)
            else:
                daily_pnl_change = 0
        else:
            daily_pnl_change = 0
        
        report = {
            "date": day_start.date().isoformat(),
            "summary": {
                "signals_generated": stats["signal_count"],
                "orders_placed": stats["order_count"],
                "fills_executed": stats["fill_count"],
                "positions_open": stats["position_count"],
                "realized_pnl": stats["realized_pnl"],
                "unrealized_pnl": stats["unrealized_pnl"],
                "total_pnl": stats["total_pnl"],
                "daily_pnl_change": daily_pnl_change,
            },
            "by_market": self.repo.get_pnl_by_market(),
            "by_signal": self.repo.get_pnl_by_signal(),
        }
        
        # Update snapshot with daily report
        latest = self.repo.get_latest_snapshot()
        if latest:
            snapshot_data = {
                "as_of_ts": latest.as_of_ts,
                "daily_report": report,
            }
            self.repo.create_snapshot(snapshot_data)
        
        logger.info(
            "daily_report_generated",
            date=report["date"],
            total_pnl=stats["total_pnl"],
            signals=stats["signal_count"],
        )
        
        return report
    
    def get_performance_summary(self) -> dict[str, Any]:
        """
        Get overall performance summary.
        
        Returns:
            Summary dict
        """
        stats = self.repo.get_aggregated_stats()
        
        # Get 7-day and 30-day stats
        stats_7d = self.repo.get_aggregated_stats(since_ts=days_ago(7))
        stats_30d = self.repo.get_aggregated_stats(since_ts=days_ago(30))
        
        return {
            "all_time": stats,
            "last_7d": stats_7d,
            "last_30d": stats_30d,
        }
