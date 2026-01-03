"""
Notifier Repository - Database operations for notifications.
"""

from datetime import datetime
from typing import Any, Optional
from uuid import UUID

from sqlalchemy.dialects.postgresql import insert

from libs.db import get_session
from libs.idempotency import make_notification_hash
from libs.logging import get_logger
from libs.models import NotificationLog
from libs.time_utils import utc_now

logger = get_logger(__name__)


class NotificationRepo:
    """Repository for notification operations."""
    
    def create_notification(
        self,
        notification_type: str,
        channel: str,
        payload: dict[str, Any],
    ) -> Optional[UUID]:
        """
        Create notification record with deduplication.
        
        Args:
            notification_type: Type (SIGNAL/ORDER/RISK/DAILY)
            channel: Channel name
            payload: Notification payload
        
        Returns:
            Notification ID if created, None if duplicate
        """
        payload_hash = make_notification_hash(notification_type, payload)
        
        with get_session() as session:
            # Check for duplicate
            existing = session.query(NotificationLog).filter(
                NotificationLog.payload_hash == payload_hash,
                NotificationLog.channel == channel,
            ).first()
            
            if existing:
                return None
            
            notification = NotificationLog(
                notification_type=notification_type,
                channel=channel,
                payload_hash=payload_hash,
                payload=payload,
                status="PENDING",
            )
            session.add(notification)
            session.commit()
            
            return notification.id
    
    def update_status(
        self,
        notification_id: UUID,
        status: str,
        error_message: Optional[str] = None,
    ) -> bool:
        """Update notification status."""
        with get_session() as session:
            updates = {
                "status": status,
            }
            
            if status == "SENT":
                updates["sent_at"] = utc_now()
            
            if error_message:
                updates["error_message"] = error_message
                updates["retry_count"] = NotificationLog.retry_count + 1
            
            result = session.query(NotificationLog).filter(
                NotificationLog.id == notification_id
            ).update(updates)
            
            session.commit()
            return result > 0
    
    def get_pending_notifications(
        self,
        limit: int = 100,
    ) -> list[NotificationLog]:
        """Get pending notifications."""
        with get_session() as session:
            return session.query(NotificationLog).filter(
                NotificationLog.status == "PENDING"
            ).limit(limit).all()
    
    def get_failed_notifications(
        self,
        max_retries: int = 3,
        limit: int = 100,
    ) -> list[NotificationLog]:
        """Get failed notifications for retry."""
        with get_session() as session:
            return session.query(NotificationLog).filter(
                NotificationLog.status == "FAILED",
                NotificationLog.retry_count < max_retries,
            ).limit(limit).all()
