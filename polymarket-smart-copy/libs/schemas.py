"""
Pydantic DTOs for data validation and serialization.
"""

from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Any, Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


# ============================================
# Enums
# ============================================

class MarketStatus(str, Enum):
    ACTIVE = "active"
    RESOLVED = "resolved"
    CLOSED = "closed"


class Side(str, Enum):
    BUY = "BUY"
    SELL = "SELL"


class OrderStatus(str, Enum):
    NEW = "NEW"
    PLACED = "PLACED"
    PARTIAL = "PARTIAL"
    FILLED = "FILLED"
    CANCELLED = "CANCELLED"
    FAILED = "FAILED"


class SignalStatus(str, Enum):
    NEW = "NEW"
    ORDERED = "ORDERED"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"


class PositionStatus(str, Enum):
    OPEN = "OPEN"
    CLOSED = "CLOSED"


class ExitRuleType(str, Enum):
    RESONANCE = "RESONANCE"
    TIME = "TIME"
    RISK = "RISK"


class ExitActionType(str, Enum):
    REDUCE = "REDUCE"
    CLOSE = "CLOSE"


class NotificationType(str, Enum):
    SIGNAL = "SIGNAL"
    ORDER = "ORDER"
    FILL = "FILL"
    RISK = "RISK"
    DAILY = "DAILY"


class SizingMode(str, Enum):
    FIXED = "fixed"
    WEIGHTED = "weighted"
    RISK_BUDGET = "risk_budget"


class Tier(str, Enum):
    S = "S"
    A = "A"
    B = "B"


# ============================================
# Market DTOs
# ============================================

class MarketOutcome(BaseModel):
    """Market outcome."""
    outcome_id: str
    name: str
    price: Decimal = Decimal("0")


class MarketDTO(BaseModel):
    """Market data transfer object."""
    market_id: str
    condition_id: Optional[str] = None
    slug: Optional[str] = None
    question: Optional[str] = None
    category: Optional[str] = None
    status: MarketStatus = MarketStatus.ACTIVE
    start_time: Optional[datetime] = None
    end_time: Optional[datetime] = None
    resolve_time: Optional[datetime] = None
    resolution: Optional[str] = None
    hot_score: Decimal = Decimal("0")
    volume_24h: Decimal = Decimal("0")
    total_volume: Decimal = Decimal("0")
    liquidity: Decimal = Decimal("0")
    spread: Decimal = Decimal("0")
    trader_count: int = 0
    outcomes: Optional[list[MarketOutcome]] = None
    raw_data: Optional[dict[str, Any]] = None

    class Config:
        from_attributes = True


# ============================================
# Trade Event DTOs
# ============================================

class TradeEventDTO(BaseModel):
    """Trade event data transfer object."""
    event_id: str
    wallet_id: str
    market_id: str
    outcome_id: Optional[str] = None
    side: Side
    price: Decimal = Decimal("0")
    size: Decimal = Decimal("0")
    notional: Decimal = Decimal("0")
    ts: datetime
    tx_hash: Optional[str] = None
    is_suspicious: bool = False
    suspicious_reason: Optional[str] = None
    raw_data: Optional[dict[str, Any]] = None

    class Config:
        from_attributes = True


class TradeActivityRaw(BaseModel):
    """Raw trade activity from API."""
    id: Optional[str] = None
    market: Optional[str] = Field(None, alias="conditionId")
    outcome: Optional[str] = Field(None, alias="outcomeIndex")
    side: Optional[str] = None
    price: Optional[str] = None
    size: Optional[str] = None
    timestamp: Optional[str] = None
    transaction_hash: Optional[str] = Field(None, alias="transactionHash")
    maker: Optional[str] = None
    taker: Optional[str] = None
    
    class Config:
        populate_by_name = True


# ============================================
# Wallet Feature DTOs
# ============================================

class WalletFeaturesDTO(BaseModel):
    """Wallet features data transfer object."""
    wallet_id: str
    as_of_date: datetime
    
    # Raw metrics
    win_rate_30d: Decimal = Decimal("0")
    profit_7d: Decimal = Decimal("0")
    profit_30d: Decimal = Decimal("0")
    buy_count_30d: int = 0
    sell_count_30d: int = 0
    markets_traded_30d: int = 0
    avg_profit_per_buy: Decimal = Decimal("0")
    avg_profit_per_sell: Decimal = Decimal("0")
    roi_30d: Decimal = Decimal("0")
    
    # 13 dimension scores
    scores: dict[str, Decimal] = Field(default_factory=dict)
    
    # Hold metrics
    median_hold_time_30d: Decimal = Decimal("0")
    avg_hold_time_30d: Decimal = Decimal("0")
    flip_rate_30d: Decimal = Decimal("0")
    
    # Copytrap
    copytrap_coeff: Decimal = Decimal("0")
    
    class Config:
        from_attributes = True


class RoundTripDTO(BaseModel):
    """Round trip for hold time calculation."""
    wallet_id: str
    market_id: str
    outcome_id: Optional[str] = None
    entry_ts: datetime
    exit_ts: Optional[datetime] = None
    hold_time_seconds: Decimal = Decimal("0")
    entry_price: Decimal = Decimal("0")
    exit_price: Decimal = Decimal("0")
    size: Decimal = Decimal("0")
    pnl: Decimal = Decimal("0")
    roi: Decimal = Decimal("0")
    is_flip: bool = False


# ============================================
# Smart Wallet DTOs
# ============================================

class SmartWalletDTO(BaseModel):
    """Smart wallet data transfer object."""
    wallet_id: str
    smart_score: Decimal = Decimal("0")
    tier: Optional[Tier] = None
    is_copy_allowed: bool = True
    reason_tags: list[str] = Field(default_factory=list)
    score_breakdown: Optional[dict[str, Any]] = None

    class Config:
        from_attributes = True


# ============================================
# Signal DTOs
# ============================================

class SignalDTO(BaseModel):
    """Signal data transfer object."""
    signal_id: str
    market_id: str
    outcome_id: Optional[str] = None
    side: Side
    window_start_ts: datetime
    window_end_ts: datetime
    threshold_n: int
    wallet_ids: list[str]
    wallet_ids_dedup: Optional[list[str]] = None
    wallet_clusters: Optional[dict[str, list[str]]] = None
    avg_smart_score: Decimal = Decimal("0")
    suggested_notional: Decimal = Decimal("0")
    status: SignalStatus = SignalStatus.NEW

    class Config:
        from_attributes = True


class SignalKeyDTO(BaseModel):
    """Signal key for aggregation."""
    market_id: str
    outcome_id: Optional[str] = None
    side: Side


# ============================================
# Order DTOs
# ============================================

class OrderRequestDTO(BaseModel):
    """Order request data transfer object."""
    signal_id: str
    market_id: str
    outcome_id: Optional[str] = None
    side: Side
    price: Decimal
    size: Decimal
    notional: Decimal
    max_slippage_bps: int = 50


class OrderDTO(BaseModel):
    """Order data transfer object."""
    order_id: UUID
    client_order_id: str
    signal_id: Optional[str] = None
    market_id: str
    outcome_id: Optional[str] = None
    side: Side
    order_type: str = "LIMIT"
    price: Decimal = Decimal("0")
    size: Decimal = Decimal("0")
    notional: Decimal = Decimal("0")
    status: OrderStatus = OrderStatus.NEW
    exchange_order_id: Optional[str] = None
    filled_size: Decimal = Decimal("0")
    avg_fill_price: Decimal = Decimal("0")
    is_dry_run: bool = True
    error_message: Optional[str] = None

    class Config:
        from_attributes = True


class FillDTO(BaseModel):
    """Fill data transfer object."""
    fill_id: str
    order_id: UUID
    price: Decimal
    size: Decimal
    notional: Decimal = Decimal("0")
    fee: Decimal = Decimal("0")
    ts: datetime
    tx_hash: Optional[str] = None

    class Config:
        from_attributes = True


# ============================================
# Position DTOs
# ============================================

class PositionDTO(BaseModel):
    """Position data transfer object."""
    position_id: UUID
    market_id: str
    outcome_id: Optional[str] = None
    net_size: Decimal = Decimal("0")
    avg_entry_price: Decimal = Decimal("0")
    total_cost: Decimal = Decimal("0")
    unrealized_pnl: Decimal = Decimal("0")
    realized_pnl: Decimal = Decimal("0")
    last_signal_id: Optional[str] = None
    entry_ts: Optional[datetime] = None
    status: PositionStatus = PositionStatus.OPEN

    class Config:
        from_attributes = True


# ============================================
# Exit Action DTOs
# ============================================

class ExitActionDTO(BaseModel):
    """Exit action data transfer object."""
    exit_action_id: str
    position_id: Optional[UUID] = None
    market_id: str
    outcome_id: Optional[str] = None
    rule_type: ExitRuleType
    rule_detail: Optional[dict[str, Any]] = None
    action_type: ExitActionType
    target_size: Decimal = Decimal("0")
    status: str = "PENDING"

    class Config:
        from_attributes = True


# ============================================
# PnL DTOs
# ============================================

class PnlSnapshotDTO(BaseModel):
    """PnL snapshot data transfer object."""
    as_of_ts: datetime
    equity: Decimal = Decimal("0")
    realized_pnl: Decimal = Decimal("0")
    unrealized_pnl: Decimal = Decimal("0")
    total_pnl: Decimal = Decimal("0")
    position_count: int = 0
    signal_count: int = 0
    order_count: int = 0
    fill_count: int = 0
    win_count: int = 0
    loss_count: int = 0
    win_rate: Decimal = Decimal("0")
    by_market: Optional[dict[str, Any]] = None
    by_signal: Optional[dict[str, Any]] = None
    by_tier: Optional[dict[str, Any]] = None

    class Config:
        from_attributes = True


# ============================================
# Notification DTOs
# ============================================

class NotificationPayload(BaseModel):
    """Notification payload."""
    notification_type: NotificationType
    title: str
    content: str
    data: Optional[dict[str, Any]] = None
    timestamp: datetime = Field(default_factory=datetime.utcnow)


class WecomMessage(BaseModel):
    """WeChat Work message format."""
    msgtype: str = "markdown"
    markdown: dict[str, str]


# ============================================
# Cursor DTOs
# ============================================

class CursorDTO(BaseModel):
    """Service cursor data transfer object."""
    service_name: str
    cursor_key: str
    cursor_value: Optional[str] = None
    cursor_ts: Optional[datetime] = None
    metadata: Optional[dict[str, Any]] = None

    class Config:
        from_attributes = True
