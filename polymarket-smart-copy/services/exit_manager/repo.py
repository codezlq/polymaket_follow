"""
Exit Manager Repository - Database operations for exit actions.
"""

from datetime import datetime
from decimal import Decimal
from typing import Any, Optional
from uuid import UUID

from sqlalchemy.dialects.postgresql import insert

from libs.db import get_session
from libs.logging import get_logger
from libs.models import ExitAction
from libs.time_utils import utc_now

logger = get_logger(__name__)


class ExitActionRepo:
    """Repository for exit action operations."""
    
    def create_exit_action(self, action_data: dict[str, Any]) -> bool:
        """
        Create exit action with idempotency.
        
        Args:
            action_data: Exit action data
        
        Returns:
            True if created, False if exists
        """
        with get_session() as session:
            stmt = insert(ExitAction).values(**action_data).on_conflict_do_nothing(
                index_elements=["exit_action_id"]
            )
            result = session.execute(stmt)
            session.commit()
            return result.rowcount > 0
    
    def get_exit_action(self, exit_action_id: str) -> Optional[ExitAction]:
        """Get exit action by ID."""
        with get_session() as session:
            return session.query(ExitAction).filter(
                ExitAction.exit_action_id == exit_action_id
            ).first()
    
    def get_pending_actions(self, limit: int = 100) -> list[ExitAction]:
        """Get pending exit actions."""
        with get_session() as session:
            return session.query(ExitAction).filter(
                ExitAction.status == "PENDING"
            ).limit(limit).all()
    
    def update_action_status(
        self,
        exit_action_id: str,
        status: str,
        order_id: Optional[UUID] = None,
    ) -> bool:
        """Update exit action status."""
        with get_session() as session:
            updates = {
                "status": status,
                "updated_at": utc_now(),
            }
            
            if order_id:
                updates["order_id"] = order_id
            
            if status == "COMPLETED":
                updates["completed_at"] = utc_now()
            
            result = session.query(ExitAction).filter(
                ExitAction.exit_action_id == exit_action_id
            ).update(updates)
            
            session.commit()
            return result > 0
    
    def get_recent_actions_for_position(
        self,
        position_id: UUID,
        limit: int = 10,
    ) -> list[ExitAction]:
        """Get recent exit actions for a position."""
        with get_session() as session:
            return session.query(ExitAction).filter(
                ExitAction.position_id == position_id
            ).order_by(
                ExitAction.created_at.desc()
            ).limit(limit).all()
