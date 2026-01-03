"""
SQLAlchemy ORM models for all database tables.
"""

from datetime import datetime
from decimal import Decimal
from typing import Any, Optional
from uuid import uuid4

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()


class Market(Base):
    """Markets table."""
    __tablename__ = "markets"
    
    market_id = Column(String(255), primary_key=True)
    condition_id = Column(String(255))
    slug = Column(String(500))
    question = Column(Text)
    category = Column(String(100))
    status = Column(String(50), default="active")
    start_time = Column(DateTime(timezone=True))
    end_time = Column(DateTime(timezone=True))
    resolve_time = Column(DateTime(timezone=True))
    resolution = Column(String(50))
    hot_score = Column(Numeric(18, 6), default=0)
    volume_24h = Column(Numeric(18, 6), default=0)
    total_volume = Column(Numeric(18, 6), default=0)
    liquidity = Column(Numeric(18, 6), default=0)
    spread = Column(Numeric(10, 6), default=0)
    trader_count = Column(Integer, default=0)
    outcomes = Column(JSONB)
    raw_data = Column(JSONB)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    updated_at = Column(DateTime(timezone=True), default=datetime.utcnow, onupdate=datetime.utcnow)


class WalletMarketPnl(Base):
    """Wallet market PnL table."""
    __tablename__ = "wallet_market_pnl"
    
    wallet_id = Column(String(255), primary_key=True)
    market_id = Column(String(255), primary_key=True)
    pnl = Column(Numeric(18, 6), default=0)
    roi = Column(Numeric(10, 6), default=0)
    buy_count = Column(Integer, default=0)
    sell_count = Column(Integer, default=0)
    buy_cost = Column(Numeric(18, 6), default=0)
    sell_revenue = Column(Numeric(18, 6), default=0)
    net_position = Column(Numeric(18, 6), default=0)
    payout = Column(Numeric(18, 6), default=0)
    pnl_method = Column(String(50), default="calculated")
    first_trade_ts = Column(DateTime(timezone=True))
    last_trade_ts = Column(DateTime(timezone=True))
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    updated_at = Column(DateTime(timezone=True), default=datetime.utcnow, onupdate=datetime.utcnow)


class ProfitWalletPool(Base):
    """Profit wallet pool table."""
    __tablename__ = "profit_wallet_pool"
    
    wallet_id = Column(String(255), primary_key=True)
    source_markets_count = Column(Integer, default=0)
    profit_7d = Column(Numeric(18, 6), default=0)
    profit_30d = Column(Numeric(18, 6), default=0)
    profit_90d = Column(Numeric(18, 6), default=0)
    total_pnl = Column(Numeric(18, 6), default=0)
    avg_roi = Column(Numeric(10, 6), default=0)
    win_rate = Column(Numeric(10, 6), default=0)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    updated_at = Column(DateTime(timezone=True), default=datetime.utcnow, onupdate=datetime.utcnow)


class WalletFeaturesDaily(Base):
    """Wallet daily features table."""
    __tablename__ = "wallet_features_daily"
    
    wallet_id = Column(String(255), primary_key=True)
    as_of_date = Column(DateTime, primary_key=True)
    
    # Raw metrics
    win_rate_30d = Column(Numeric(10, 6), default=0)
    profit_7d = Column(Numeric(18, 6), default=0)
    profit_30d = Column(Numeric(18, 6), default=0)
    buy_count_30d = Column(Integer, default=0)
    sell_count_30d = Column(Integer, default=0)
    total_buy_cost_30d = Column(Numeric(18, 6), default=0)
    total_sell_revenue_30d = Column(Numeric(18, 6), default=0)
    markets_traded_30d = Column(Integer, default=0)
    avg_profit_per_buy = Column(Numeric(18, 6), default=0)
    avg_profit_per_sell = Column(Numeric(18, 6), default=0)
    roi_30d = Column(Numeric(10, 6), default=0)
    
    # Total profit
    total_profit = Column(Numeric(18, 6), default=0)
    total_profit_pos = Column(Numeric(18, 6), default=0)
    total_loss = Column(Numeric(18, 6), default=0)
    
    # Concentration ratios
    profit_top1_ratio = Column(Numeric(10, 6), default=0)
    profit_top5_ratio = Column(Numeric(10, 6), default=0)
    profit_top10_ratio = Column(Numeric(10, 6), default=0)
    loss_top1_ratio = Column(Numeric(10, 6), default=0)
    loss_top5_ratio = Column(Numeric(10, 6), default=0)
    loss_top10_ratio = Column(Numeric(10, 6), default=0)
    
    # 13-dimension scores
    score_1 = Column(Numeric(10, 6), default=0)
    score_2 = Column(Numeric(10, 6), default=0)
    score_3 = Column(Numeric(10, 6), default=0)
    score_4 = Column(Numeric(10, 6), default=0)
    score_5 = Column(Numeric(10, 6), default=0)
    score_6 = Column(Numeric(10, 6), default=0)
    score_7 = Column(Numeric(10, 6), default=0)
    score_8 = Column(Numeric(10, 6), default=0)
    score_9 = Column(Numeric(10, 6), default=0)
    score_10 = Column(Numeric(10, 6), default=0)
    score_11 = Column(Numeric(10, 6), default=0)
    score_12 = Column(Numeric(10, 6), default=0)
    score_13 = Column(Numeric(10, 6), default=0)
    
    # Log/percentile fixes
    score_2_log_fix = Column(Numeric(10, 6), default=0)
    score_2_pct_fix = Column(Numeric(10, 6), default=0)
    score_3_log_fix = Column(Numeric(10, 6), default=0)
    score_3_pct_fix = Column(Numeric(10, 6), default=0)
    score_7_log_fix = Column(Numeric(10, 6), default=0)
    score_7_pct_fix = Column(Numeric(10, 6), default=0)
    
    # Hold metrics
    median_hold_time_30d = Column(Numeric(18, 6), default=0)
    avg_hold_time_30d = Column(Numeric(18, 6), default=0)
    flip_rate_30d = Column(Numeric(10, 6), default=0)
    hold_score = Column(Numeric(10, 6), default=0)
    
    # Copytrap
    copytrap_coeff = Column(Numeric(10, 6), default=0)
    copytrap_events = Column(Integer, default=0)
    
    raw_data = Column(JSONB)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    updated_at = Column(DateTime(timezone=True), default=datetime.utcnow, onupdate=datetime.utcnow)


class SmartWallet(Base):
    """Smart wallets table."""
    __tablename__ = "smart_wallets"
    
    wallet_id = Column(String(255), primary_key=True)
    smart_score = Column(Numeric(10, 6), default=0)
    tier = Column(String(10))
    is_copy_allowed = Column(Boolean, default=True)
    reason_tags = Column(JSONB, default=[])
    feature_snapshot = Column(JSONB)
    score_breakdown = Column(JSONB)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    updated_at = Column(DateTime(timezone=True), default=datetime.utcnow, onupdate=datetime.utcnow)


class WalletTradeEvent(Base):
    """Wallet trade events table."""
    __tablename__ = "wallet_trade_events"
    
    event_id = Column(String(255), primary_key=True)
    wallet_id = Column(String(255), nullable=False)
    market_id = Column(String(255), nullable=False)
    outcome_id = Column(String(255))
    side = Column(String(10), nullable=False)
    price = Column(Numeric(18, 8), default=0)
    size = Column(Numeric(18, 8), default=0)
    notional = Column(Numeric(18, 6), default=0)
    ts = Column(DateTime(timezone=True), nullable=False)
    tx_hash = Column(String(255))
    is_suspicious = Column(Boolean, default=False)
    suspicious_reason = Column(String(255))
    raw_data = Column(JSONB)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)


class Signal(Base):
    """Signals table."""
    __tablename__ = "signals"
    
    signal_id = Column(String(255), primary_key=True)
    market_id = Column(String(255), nullable=False)
    outcome_id = Column(String(255))
    side = Column(String(10), nullable=False)
    window_start_ts = Column(DateTime(timezone=True), nullable=False)
    window_end_ts = Column(DateTime(timezone=True), nullable=False)
    threshold_n = Column(Integer, nullable=False)
    wallet_ids = Column(JSONB, nullable=False)
    wallet_ids_dedup = Column(JSONB)
    wallet_clusters = Column(JSONB)
    avg_smart_score = Column(Numeric(10, 6), default=0)
    suggested_notional = Column(Numeric(18, 6), default=0)
    status = Column(String(50), default="NEW")
    expired_at = Column(DateTime(timezone=True))
    raw_data = Column(JSONB)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    updated_at = Column(DateTime(timezone=True), default=datetime.utcnow, onupdate=datetime.utcnow)


class Order(Base):
    """Orders table."""
    __tablename__ = "orders"
    
    order_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    client_order_id = Column(String(255), unique=True, nullable=False)
    signal_id = Column(String(255))
    market_id = Column(String(255), nullable=False)
    outcome_id = Column(String(255))
    side = Column(String(10), nullable=False)
    order_type = Column(String(50), default="LIMIT")
    price = Column(Numeric(18, 8), default=0)
    size = Column(Numeric(18, 8), default=0)
    notional = Column(Numeric(18, 6), default=0)
    status = Column(String(50), default="NEW")
    exchange_order_id = Column(String(255))
    filled_size = Column(Numeric(18, 8), default=0)
    avg_fill_price = Column(Numeric(18, 8), default=0)
    is_dry_run = Column(Boolean, default=True)
    error_message = Column(Text)
    retry_count = Column(Integer, default=0)
    placed_at = Column(DateTime(timezone=True))
    filled_at = Column(DateTime(timezone=True))
    raw_data = Column(JSONB)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    updated_at = Column(DateTime(timezone=True), default=datetime.utcnow, onupdate=datetime.utcnow)
    
    fills = relationship("Fill", back_populates="order")


class Fill(Base):
    """Fills table."""
    __tablename__ = "fills"
    
    fill_id = Column(String(255), primary_key=True)
    order_id = Column(UUID(as_uuid=True), ForeignKey("orders.order_id"), nullable=False)
    price = Column(Numeric(18, 8), nullable=False)
    size = Column(Numeric(18, 8), nullable=False)
    notional = Column(Numeric(18, 6), default=0)
    fee = Column(Numeric(18, 6), default=0)
    ts = Column(DateTime(timezone=True), nullable=False)
    tx_hash = Column(String(255))
    raw_data = Column(JSONB)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    
    order = relationship("Order", back_populates="fills")


class Position(Base):
    """Positions table."""
    __tablename__ = "positions"
    
    position_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    market_id = Column(String(255), nullable=False)
    outcome_id = Column(String(255))
    net_size = Column(Numeric(18, 8), default=0)
    avg_entry_price = Column(Numeric(18, 8), default=0)
    total_cost = Column(Numeric(18, 6), default=0)
    unrealized_pnl = Column(Numeric(18, 6), default=0)
    realized_pnl = Column(Numeric(18, 6), default=0)
    last_signal_id = Column(String(255))
    entry_ts = Column(DateTime(timezone=True))
    last_update_ts = Column(DateTime(timezone=True), default=datetime.utcnow)
    status = Column(String(50), default="OPEN")
    raw_data = Column(JSONB)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    updated_at = Column(DateTime(timezone=True), default=datetime.utcnow, onupdate=datetime.utcnow)
    
    __table_args__ = (
        UniqueConstraint("market_id", "outcome_id", name="uq_positions_market_outcome"),
    )


class ExitAction(Base):
    """Exit actions table."""
    __tablename__ = "exit_actions"
    
    exit_action_id = Column(String(255), primary_key=True)
    position_id = Column(UUID(as_uuid=True), ForeignKey("positions.position_id"))
    market_id = Column(String(255), nullable=False)
    outcome_id = Column(String(255))
    rule_type = Column(String(50), nullable=False)
    rule_detail = Column(JSONB)
    action_type = Column(String(50), nullable=False)
    target_size = Column(Numeric(18, 8), default=0)
    status = Column(String(50), default="PENDING")
    order_id = Column(UUID(as_uuid=True), ForeignKey("orders.order_id"))
    triggered_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    completed_at = Column(DateTime(timezone=True))
    raw_data = Column(JSONB)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    updated_at = Column(DateTime(timezone=True), default=datetime.utcnow, onupdate=datetime.utcnow)


class PnlSnapshot(Base):
    """PnL snapshots table."""
    __tablename__ = "pnl_snapshots"
    
    as_of_ts = Column(DateTime(timezone=True), primary_key=True)
    equity = Column(Numeric(18, 6), default=0)
    realized_pnl = Column(Numeric(18, 6), default=0)
    unrealized_pnl = Column(Numeric(18, 6), default=0)
    total_pnl = Column(Numeric(18, 6), default=0)
    position_count = Column(Integer, default=0)
    signal_count = Column(Integer, default=0)
    order_count = Column(Integer, default=0)
    fill_count = Column(Integer, default=0)
    win_count = Column(Integer, default=0)
    loss_count = Column(Integer, default=0)
    win_rate = Column(Numeric(10, 6), default=0)
    by_market = Column(JSONB)
    by_signal = Column(JSONB)
    by_tier = Column(JSONB)
    daily_report = Column(JSONB)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)


class NotificationLog(Base):
    """Notification logs table."""
    __tablename__ = "notifications_log"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    notification_type = Column(String(50), nullable=False)
    channel = Column(String(50), nullable=False)
    payload_hash = Column(String(255))
    payload = Column(JSONB, nullable=False)
    status = Column(String(50), default="PENDING")
    retry_count = Column(Integer, default=0)
    error_message = Column(Text)
    sent_at = Column(DateTime(timezone=True))
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    
    __table_args__ = (
        UniqueConstraint("payload_hash", "channel", name="uq_notifications_payload_channel"),
    )


class ServiceCursor(Base):
    """Service cursors table for checkpointing."""
    __tablename__ = "service_cursors"
    
    service_name = Column(String(255), primary_key=True)
    cursor_key = Column(String(255), primary_key=True)
    cursor_value = Column(Text)
    cursor_ts = Column(DateTime(timezone=True))
    metadata = Column(JSONB)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    updated_at = Column(DateTime(timezone=True), default=datetime.utcnow, onupdate=datetime.utcnow)


class WalletRoundTrip(Base):
    """Wallet round trips for hold time calculation."""
    __tablename__ = "wallet_round_trips"
    
    round_trip_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    wallet_id = Column(String(255), nullable=False)
    market_id = Column(String(255), nullable=False)
    outcome_id = Column(String(255))
    entry_ts = Column(DateTime(timezone=True), nullable=False)
    exit_ts = Column(DateTime(timezone=True))
    hold_time_seconds = Column(Numeric(18, 2), default=0)
    entry_price = Column(Numeric(18, 8), default=0)
    exit_price = Column(Numeric(18, 8), default=0)
    size = Column(Numeric(18, 8), default=0)
    pnl = Column(Numeric(18, 6), default=0)
    roi = Column(Numeric(10, 6), default=0)
    is_flip = Column(Boolean, default=False)
    raw_data = Column(JSONB)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)
