"""
Notifier Service - Sends notifications.
"""

import os
from typing import Any, Optional

from libs.logging import get_logger, new_trace_id
from libs.redis_client import get_redis_client, RedisClient
from libs.time_utils import utc_now
from libs.utils import load_config, get_config_value

from services.notifier.repo import NotificationRepo
from services.notifier.channels.wecom import WecomChannel

logger = get_logger(__name__)


class NotifierService:
    """
    Service for sending notifications.
    
    Supports:
    - Multiple channels (WeChat Work)
    - Multiple notification types
    - Deduplication
    - Retry handling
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
            redis_client: Redis client for stream consumption
        """
        self.config = config or load_config()
        self.redis = redis_client or get_redis_client()
        self.repo = NotificationRepo()
        
        # Check if notifications enabled
        self.enabled = get_config_value(self.config, "notify.wecom.enabled", False)
        
        # Initialize channels
        wecom_channels = get_config_value(self.config, "notify.wecom.channels", {})
        
        self.channels = {
            "signal": WecomChannel(
                webhook_url=wecom_channels.get("signal") or os.getenv("WECOM_WEBHOOK_SIGNAL")
            ),
            "risk": WecomChannel(
                webhook_url=wecom_channels.get("risk") or os.getenv("WECOM_WEBHOOK_RISK")
            ),
            "daily": WecomChannel(
                webhook_url=wecom_channels.get("daily") or os.getenv("WECOM_WEBHOOK_DAILY")
            ),
        }
        
        # Stream settings
        self.signal_stream = get_config_value(
            self.config, "redis.streams.signals", "stream:signals"
        )
        self.order_stream = get_config_value(
            self.config, "redis.streams.orders", "stream:orders"
        )
    
    def notify_signal(
        self,
        signal_id: str,
        market_id: str,
        side: str,
        wallet_count: int,
        suggested_notional: float,
    ) -> bool:
        """
        Send signal notification.
        
        Args:
            Various signal details
        
        Returns:
            True if sent
        """
        if not self.enabled:
            return True
        
        payload = {
            "signal_id": signal_id,
            "market_id": market_id,
            "side": side,
            "wallet_count": wallet_count,
            "suggested_notional": suggested_notional,
        }
        
        # Create record with deduplication
        notification_id = self.repo.create_notification(
            notification_type="SIGNAL",
            channel="wecom",
            payload=payload,
        )
        
        if not notification_id:
            return True  # Already sent (dedupe)
        
        # Format and send
        message = WecomChannel.format_signal_message(
            signal_id=signal_id,
            market_id=market_id,
            side=side,
            wallet_count=wallet_count,
            suggested_notional=suggested_notional,
        )
        
        success = self.channels["signal"].send_markdown(message)
        
        self.repo.update_status(
            notification_id=notification_id,
            status="SENT" if success else "FAILED",
        )
        
        return success
    
    def notify_order(
        self,
        order_id: str,
        signal_id: str,
        status: str,
        filled_size: float,
        is_dry_run: bool,
    ) -> bool:
        """Send order notification."""
        if not self.enabled:
            return True
        
        payload = {
            "order_id": order_id,
            "signal_id": signal_id,
            "status": status,
            "filled_size": filled_size,
            "is_dry_run": is_dry_run,
        }
        
        notification_id = self.repo.create_notification(
            notification_type="ORDER",
            channel="wecom",
            payload=payload,
        )
        
        if not notification_id:
            return True
        
        message = WecomChannel.format_order_message(
            order_id=order_id,
            signal_id=signal_id,
            status=status,
            filled_size=filled_size,
            is_dry_run=is_dry_run,
        )
        
        success = self.channels["signal"].send_markdown(message)
        
        self.repo.update_status(
            notification_id=notification_id,
            status="SENT" if success else "FAILED",
        )
        
        return success
    
    def notify_risk(
        self,
        rule_type: str,
        market_id: str,
        detail: dict[str, Any],
    ) -> bool:
        """Send risk alert notification."""
        if not self.enabled:
            return True
        
        payload = {
            "rule_type": rule_type,
            "market_id": market_id,
            "detail": detail,
        }
        
        notification_id = self.repo.create_notification(
            notification_type="RISK",
            channel="wecom",
            payload=payload,
        )
        
        if not notification_id:
            return True
        
        message = WecomChannel.format_risk_message(
            rule_type=rule_type,
            market_id=market_id,
            detail=detail,
        )
        
        success = self.channels["risk"].send_markdown(message)
        
        self.repo.update_status(
            notification_id=notification_id,
            status="SENT" if success else "FAILED",
        )
        
        return success
    
    def notify_daily_report(self, report: dict[str, Any]) -> bool:
        """Send daily report notification."""
        if not self.enabled:
            return True
        
        payload = {
            "date": report.get("date"),
            "summary": report.get("summary"),
        }
        
        notification_id = self.repo.create_notification(
            notification_type="DAILY",
            channel="wecom",
            payload=payload,
        )
        
        if not notification_id:
            return True
        
        message = WecomChannel.format_daily_report(report)
        
        success = self.channels["daily"].send_markdown(message)
        
        self.repo.update_status(
            notification_id=notification_id,
            status="SENT" if success else "FAILED",
        )
        
        return success
    
    def process_pending(self) -> int:
        """
        Process pending notifications.
        
        Returns:
            Number processed
        """
        pending = self.repo.get_pending_notifications()
        processed = 0
        
        for notification in pending:
            try:
                # Determine channel and format
                if notification.notification_type == "SIGNAL":
                    message = WecomChannel.format_signal_message(**notification.payload)
                    channel = self.channels["signal"]
                elif notification.notification_type == "RISK":
                    message = WecomChannel.format_risk_message(**notification.payload)
                    channel = self.channels["risk"]
                elif notification.notification_type == "DAILY":
                    message = WecomChannel.format_daily_report(notification.payload)
                    channel = self.channels["daily"]
                else:
                    continue
                
                success = channel.send_markdown(message)
                
                self.repo.update_status(
                    notification_id=notification.id,
                    status="SENT" if success else "FAILED",
                )
                
                if success:
                    processed += 1
                    
            except Exception as e:
                logger.error(
                    "notification_processing_error",
                    notification_id=str(notification.id),
                    error=str(e),
                )
        
        return processed
    
    def retry_failed(self) -> int:
        """
        Retry failed notifications.
        
        Returns:
            Number retried successfully
        """
        failed = self.repo.get_failed_notifications(max_retries=3)
        retried = 0
        
        for notification in failed:
            try:
                # Same logic as process_pending
                if notification.notification_type == "SIGNAL":
                    message = WecomChannel.format_signal_message(**notification.payload)
                    channel = self.channels["signal"]
                elif notification.notification_type == "RISK":
                    message = WecomChannel.format_risk_message(**notification.payload)
                    channel = self.channels["risk"]
                else:
                    continue
                
                success = channel.send_markdown(message)
                
                self.repo.update_status(
                    notification_id=notification.id,
                    status="SENT" if success else "FAILED",
                    error_message=None if success else "retry failed",
                )
                
                if success:
                    retried += 1
                    
            except Exception as e:
                self.repo.update_status(
                    notification_id=notification.id,
                    status="FAILED",
                    error_message=str(e),
                )
        
        return retried
