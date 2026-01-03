"""
PnL Reporter Service

Generates PnL reports and snapshots:
- Full chain attribution (signal → orders → fills → positions → pnl)
- Hourly snapshots
- Daily reports
"""

from services.pnl_reporter.service import PnlReporterService

__all__ = ["PnlReporterService"]
