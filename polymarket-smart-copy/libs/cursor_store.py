"""
Service cursor management for checkpointing and resumable operations.

Enables each service to track progress and resume from last known state.
"""

from datetime import datetime, timedelta
from typing import Any, Optional, Tuple

from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert

from libs.db import get_session
from libs.logging import get_logger
from libs.models import ServiceCursor
from libs.time_utils import utc_now

logger = get_logger(__name__)


class CursorStore:
    """
    Store and retrieve service cursors for resumable operations.
    
    Each service can store multiple cursors identified by (service_name, cursor_key).
    Supports safety backfill to prevent missing data due to API delays.
    """
    
    def __init__(
        self,
        service_name: str,
        safety_backfill_seconds: int = 300,
    ):
        """
        Initialize cursor store.
        
        Args:
            service_name: Name of the service using this store
            safety_backfill_seconds: Seconds to backfill when resuming
        """
        self.service_name = service_name
        self.safety_backfill_seconds = safety_backfill_seconds
    
    def get_cursor(
        self,
        cursor_key: str,
    ) -> Optional[str]:
        """
        Get cursor value.
        
        Args:
            cursor_key: Cursor identifier
        
        Returns:
            Cursor value or None if not found
        """
        with get_session() as session:
            cursor = session.query(ServiceCursor).filter(
                ServiceCursor.service_name == self.service_name,
                ServiceCursor.cursor_key == cursor_key,
            ).first()
            
            if cursor:
                return cursor.cursor_value
            return None
    
    def get_cursor_ts(
        self,
        cursor_key: str,
    ) -> Optional[datetime]:
        """
        Get cursor timestamp.
        
        Args:
            cursor_key: Cursor identifier
        
        Returns:
            Cursor timestamp or None if not found
        """
        with get_session() as session:
            cursor = session.query(ServiceCursor).filter(
                ServiceCursor.service_name == self.service_name,
                ServiceCursor.cursor_key == cursor_key,
            ).first()
            
            if cursor:
                return cursor.cursor_ts
            return None
    
    def get_cursor_with_backfill(
        self,
        cursor_key: str,
        default_lookback_days: int = 7,
    ) -> Tuple[Optional[datetime], datetime]:
        """
        Get cursor timestamp with safety backfill applied.
        
        This is the recommended method for resumable data fetching.
        Returns both the raw cursor and the safe start time (with backfill).
        
        Args:
            cursor_key: Cursor identifier
            default_lookback_days: Days to look back if no cursor exists
        
        Returns:
            Tuple of (raw_cursor_ts, safe_start_ts)
        """
        raw_ts = self.get_cursor_ts(cursor_key)
        
        if raw_ts:
            # Apply safety backfill
            safe_ts = raw_ts - timedelta(seconds=self.safety_backfill_seconds)
        else:
            # No cursor, use default lookback
            safe_ts = utc_now() - timedelta(days=default_lookback_days)
        
        logger.debug(
            "cursor_get_with_backfill",
            service=self.service_name,
            cursor_key=cursor_key,
            raw_ts=raw_ts.isoformat() if raw_ts else None,
            safe_ts=safe_ts.isoformat(),
            backfill_seconds=self.safety_backfill_seconds,
        )
        
        return raw_ts, safe_ts
    
    def set_cursor(
        self,
        cursor_key: str,
        cursor_value: Optional[str] = None,
        cursor_ts: Optional[datetime] = None,
        metadata: Optional[dict[str, Any]] = None,
    ) -> None:
        """
        Set cursor value (upsert).
        
        Args:
            cursor_key: Cursor identifier
            cursor_value: Cursor value (string)
            cursor_ts: Cursor timestamp
            metadata: Additional metadata to store
        """
        with get_session() as session:
            stmt = insert(ServiceCursor).values(
                service_name=self.service_name,
                cursor_key=cursor_key,
                cursor_value=cursor_value,
                cursor_ts=cursor_ts or utc_now(),
                metadata=metadata,
                updated_at=utc_now(),
            ).on_conflict_do_update(
                index_elements=["service_name", "cursor_key"],
                set_={
                    "cursor_value": cursor_value,
                    "cursor_ts": cursor_ts or utc_now(),
                    "metadata": metadata,
                    "updated_at": utc_now(),
                }
            )
            
            session.execute(stmt)
            session.commit()
            
            logger.debug(
                "cursor_set",
                service=self.service_name,
                cursor_key=cursor_key,
                cursor_value=cursor_value,
                cursor_ts=cursor_ts.isoformat() if cursor_ts else None,
            )
    
    def update_cursor_ts(
        self,
        cursor_key: str,
        cursor_ts: datetime,
    ) -> None:
        """
        Update cursor timestamp only.
        
        Args:
            cursor_key: Cursor identifier
            cursor_ts: New cursor timestamp
        """
        self.set_cursor(cursor_key, cursor_ts=cursor_ts)
    
    def delete_cursor(
        self,
        cursor_key: str,
    ) -> bool:
        """
        Delete a cursor.
        
        Args:
            cursor_key: Cursor identifier
        
        Returns:
            True if cursor was deleted, False if not found
        """
        with get_session() as session:
            result = session.query(ServiceCursor).filter(
                ServiceCursor.service_name == self.service_name,
                ServiceCursor.cursor_key == cursor_key,
            ).delete()
            
            session.commit()
            
            logger.debug(
                "cursor_delete",
                service=self.service_name,
                cursor_key=cursor_key,
                deleted=result > 0,
            )
            
            return result > 0
    
    def list_cursors(self) -> list[dict[str, Any]]:
        """
        List all cursors for this service.
        
        Returns:
            List of cursor dicts
        """
        with get_session() as session:
            cursors = session.query(ServiceCursor).filter(
                ServiceCursor.service_name == self.service_name,
            ).all()
            
            return [
                {
                    "cursor_key": c.cursor_key,
                    "cursor_value": c.cursor_value,
                    "cursor_ts": c.cursor_ts,
                    "metadata": c.metadata,
                    "updated_at": c.updated_at,
                }
                for c in cursors
            ]
    
    def reset_all_cursors(self) -> int:
        """
        Delete all cursors for this service.
        
        Returns:
            Number of cursors deleted
        """
        with get_session() as session:
            result = session.query(ServiceCursor).filter(
                ServiceCursor.service_name == self.service_name,
            ).delete()
            
            session.commit()
            
            logger.info(
                "cursor_reset_all",
                service=self.service_name,
                deleted_count=result,
            )
            
            return result


def get_cursor_store(
    service_name: str,
    safety_backfill_seconds: int = 300,
) -> CursorStore:
    """
    Factory function to create a cursor store for a service.
    
    Args:
        service_name: Name of the service
        safety_backfill_seconds: Seconds to backfill when resuming
    
    Returns:
        CursorStore instance
    """
    return CursorStore(
        service_name=service_name,
        safety_backfill_seconds=safety_backfill_seconds,
    )
