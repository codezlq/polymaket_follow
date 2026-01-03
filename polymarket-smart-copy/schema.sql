-- Polymarket Smart Copy Trading System
-- Database Schema (PostgreSQL 15+)
-- All tables include idempotency keys with UNIQUE constraints

-- Enable extensions
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- ============================================
-- 1. markets - 市场信息
-- ============================================
CREATE TABLE IF NOT EXISTS markets (
    market_id VARCHAR(255) PRIMARY KEY,
    condition_id VARCHAR(255),
    slug VARCHAR(500),
    question TEXT,
    category VARCHAR(100),
    status VARCHAR(50) NOT NULL DEFAULT 'active',  -- active/resolved/closed
    start_time TIMESTAMPTZ,
    end_time TIMESTAMPTZ,
    resolve_time TIMESTAMPTZ,
    resolution VARCHAR(50),  -- YES/NO/NULL
    hot_score DECIMAL(18, 6) DEFAULT 0,
    volume_24h DECIMAL(18, 6) DEFAULT 0,
    total_volume DECIMAL(18, 6) DEFAULT 0,
    liquidity DECIMAL(18, 6) DEFAULT 0,
    spread DECIMAL(10, 6) DEFAULT 0,
    trader_count INTEGER DEFAULT 0,
    outcomes JSONB,  -- [{outcome_id, name, price}]
    raw_data JSONB,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_markets_category_status ON markets(category, status);
CREATE INDEX IF NOT EXISTS idx_markets_resolve_time ON markets(resolve_time DESC NULLS LAST);
CREATE INDEX IF NOT EXISTS idx_markets_hot_score ON markets(hot_score DESC);
CREATE INDEX IF NOT EXISTS idx_markets_status ON markets(status);
CREATE INDEX IF NOT EXISTS idx_markets_updated_at ON markets(updated_at DESC);

-- ============================================
-- 2. wallet_market_pnl - 钱包市场盈亏
-- ============================================
CREATE TABLE IF NOT EXISTS wallet_market_pnl (
    wallet_id VARCHAR(255) NOT NULL,
    market_id VARCHAR(255) NOT NULL,
    pnl DECIMAL(18, 6) DEFAULT 0,
    roi DECIMAL(10, 6) DEFAULT 0,
    buy_count INTEGER DEFAULT 0,
    sell_count INTEGER DEFAULT 0,
    buy_cost DECIMAL(18, 6) DEFAULT 0,
    sell_revenue DECIMAL(18, 6) DEFAULT 0,
    net_position DECIMAL(18, 6) DEFAULT 0,
    payout DECIMAL(18, 6) DEFAULT 0,
    pnl_method VARCHAR(50) DEFAULT 'calculated',  -- calculated/payout/estimated
    first_trade_ts TIMESTAMPTZ,
    last_trade_ts TIMESTAMPTZ,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW(),
    PRIMARY KEY (wallet_id, market_id)
);

CREATE INDEX IF NOT EXISTS idx_wallet_market_pnl_wallet ON wallet_market_pnl(wallet_id);
CREATE INDEX IF NOT EXISTS idx_wallet_market_pnl_market ON wallet_market_pnl(market_id);
CREATE INDEX IF NOT EXISTS idx_wallet_market_pnl_pnl ON wallet_market_pnl(pnl DESC);

-- ============================================
-- 3. profit_wallet_pool - 盈利钱包池
-- ============================================
CREATE TABLE IF NOT EXISTS profit_wallet_pool (
    wallet_id VARCHAR(255) PRIMARY KEY,
    source_markets_count INTEGER DEFAULT 0,
    profit_7d DECIMAL(18, 6) DEFAULT 0,
    profit_30d DECIMAL(18, 6) DEFAULT 0,
    profit_90d DECIMAL(18, 6) DEFAULT 0,
    total_pnl DECIMAL(18, 6) DEFAULT 0,
    avg_roi DECIMAL(10, 6) DEFAULT 0,
    win_rate DECIMAL(10, 6) DEFAULT 0,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_profit_wallet_pool_profit ON profit_wallet_pool(profit_30d DESC);
CREATE INDEX IF NOT EXISTS idx_profit_wallet_pool_updated ON profit_wallet_pool(updated_at DESC);

-- ============================================
-- 4. wallet_features_daily - 钱包每日特征
-- ============================================
CREATE TABLE IF NOT EXISTS wallet_features_daily (
    wallet_id VARCHAR(255) NOT NULL,
    as_of_date DATE NOT NULL,
    
    -- Raw metrics
    win_rate_30d DECIMAL(10, 6) DEFAULT 0,
    profit_7d DECIMAL(18, 6) DEFAULT 0,
    profit_30d DECIMAL(18, 6) DEFAULT 0,
    buy_count_30d INTEGER DEFAULT 0,
    sell_count_30d INTEGER DEFAULT 0,
    total_buy_cost_30d DECIMAL(18, 6) DEFAULT 0,
    total_sell_revenue_30d DECIMAL(18, 6) DEFAULT 0,
    markets_traded_30d INTEGER DEFAULT 0,
    avg_profit_per_buy DECIMAL(18, 6) DEFAULT 0,
    avg_profit_per_sell DECIMAL(18, 6) DEFAULT 0,
    roi_30d DECIMAL(10, 6) DEFAULT 0,
    
    -- Total profit (top 30 markets)
    total_profit DECIMAL(18, 6) DEFAULT 0,
    total_profit_pos DECIMAL(18, 6) DEFAULT 0,
    total_loss DECIMAL(18, 6) DEFAULT 0,
    
    -- Concentration ratios
    profit_top1_ratio DECIMAL(10, 6) DEFAULT 0,
    profit_top5_ratio DECIMAL(10, 6) DEFAULT 0,
    profit_top10_ratio DECIMAL(10, 6) DEFAULT 0,
    loss_top1_ratio DECIMAL(10, 6) DEFAULT 0,
    loss_top5_ratio DECIMAL(10, 6) DEFAULT 0,
    loss_top10_ratio DECIMAL(10, 6) DEFAULT 0,
    
    -- 13-dimension scores
    score_1 DECIMAL(10, 6) DEFAULT 0,  -- win_rate
    score_2 DECIMAL(10, 6) DEFAULT 0,  -- profit_7d
    score_3 DECIMAL(10, 6) DEFAULT 0,  -- profit_30d
    score_4 DECIMAL(10, 6) DEFAULT 0,  -- avg_profit_buy
    score_5 DECIMAL(10, 6) DEFAULT 0,  -- avg_profit_sell
    score_6 DECIMAL(10, 6) DEFAULT 0,  -- style
    score_7 DECIMAL(10, 6) DEFAULT 0,  -- total_profit
    score_8 DECIMAL(10, 6) DEFAULT 0,  -- top1_concentration
    score_9 DECIMAL(10, 6) DEFAULT 0,  -- top5_concentration
    score_10 DECIMAL(10, 6) DEFAULT 0, -- top10_concentration
    score_11 DECIMAL(10, 6) DEFAULT 0, -- loss_top1
    score_12 DECIMAL(10, 6) DEFAULT 0, -- loss_top5
    score_13 DECIMAL(10, 6) DEFAULT 0, -- loss_top10
    
    -- Log/percentile fixes for bias correction
    score_2_log_fix DECIMAL(10, 6) DEFAULT 0,
    score_2_pct_fix DECIMAL(10, 6) DEFAULT 0,
    score_3_log_fix DECIMAL(10, 6) DEFAULT 0,
    score_3_pct_fix DECIMAL(10, 6) DEFAULT 0,
    score_7_log_fix DECIMAL(10, 6) DEFAULT 0,
    score_7_pct_fix DECIMAL(10, 6) DEFAULT 0,
    
    -- Hold metrics
    median_hold_time_30d DECIMAL(18, 6) DEFAULT 0,  -- seconds
    avg_hold_time_30d DECIMAL(18, 6) DEFAULT 0,     -- seconds
    flip_rate_30d DECIMAL(10, 6) DEFAULT 0,
    hold_score DECIMAL(10, 6) DEFAULT 0,
    
    -- Copytrap coefficient
    copytrap_coeff DECIMAL(10, 6) DEFAULT 0,
    copytrap_events INTEGER DEFAULT 0,
    
    raw_data JSONB,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW(),
    PRIMARY KEY (wallet_id, as_of_date)
);

CREATE INDEX IF NOT EXISTS idx_wallet_features_wallet ON wallet_features_daily(wallet_id);
CREATE INDEX IF NOT EXISTS idx_wallet_features_date ON wallet_features_daily(as_of_date DESC);

-- ============================================
-- 5. smart_wallets - 聪明钱库
-- ============================================
CREATE TABLE IF NOT EXISTS smart_wallets (
    wallet_id VARCHAR(255) PRIMARY KEY,
    smart_score DECIMAL(10, 6) DEFAULT 0,
    tier VARCHAR(10),  -- S/A/B
    is_copy_allowed BOOLEAN DEFAULT true,
    reason_tags JSONB DEFAULT '[]',  -- 淘汰原因/风险提示
    feature_snapshot JSONB,  -- 评分时的特征快照
    score_breakdown JSONB,   -- 各维度得分明细
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_smart_wallets_tier ON smart_wallets(tier);
CREATE INDEX IF NOT EXISTS idx_smart_wallets_score ON smart_wallets(smart_score DESC);
CREATE INDEX IF NOT EXISTS idx_smart_wallets_copy_allowed ON smart_wallets(is_copy_allowed);

-- ============================================
-- 6. wallet_trade_events - 钱包交易事件
-- ============================================
CREATE TABLE IF NOT EXISTS wallet_trade_events (
    event_id VARCHAR(255) PRIMARY KEY,  -- hash(wallet_id+market_id+side+price+size+ts)
    wallet_id VARCHAR(255) NOT NULL,
    market_id VARCHAR(255) NOT NULL,
    outcome_id VARCHAR(255),
    side VARCHAR(10) NOT NULL,  -- BUY/SELL
    price DECIMAL(18, 8) DEFAULT 0,
    size DECIMAL(18, 8) DEFAULT 0,
    notional DECIMAL(18, 6) DEFAULT 0,
    ts TIMESTAMPTZ NOT NULL,
    tx_hash VARCHAR(255),
    is_suspicious BOOLEAN DEFAULT false,  -- copytrap 可疑标记
    suspicious_reason VARCHAR(255),
    raw_data JSONB,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_wallet_events_wallet ON wallet_trade_events(wallet_id, ts DESC);
CREATE INDEX IF NOT EXISTS idx_wallet_events_market ON wallet_trade_events(market_id, ts DESC);
CREATE INDEX IF NOT EXISTS idx_wallet_events_ts ON wallet_trade_events(ts DESC);
CREATE INDEX IF NOT EXISTS idx_wallet_events_suspicious ON wallet_trade_events(is_suspicious);

-- ============================================
-- 7. signals - 跟单信号
-- ============================================
CREATE TABLE IF NOT EXISTS signals (
    signal_id VARCHAR(255) PRIMARY KEY,  -- hash(signal_key+window_start+sorted(wallet_ids))
    market_id VARCHAR(255) NOT NULL,
    outcome_id VARCHAR(255),
    side VARCHAR(10) NOT NULL,  -- BUY/SELL
    window_start_ts TIMESTAMPTZ NOT NULL,
    window_end_ts TIMESTAMPTZ NOT NULL,
    threshold_n INTEGER NOT NULL,
    wallet_ids JSONB NOT NULL,       -- 原始钱包列表
    wallet_ids_dedup JSONB,          -- 去分身后的钱包列表
    wallet_clusters JSONB,           -- 分身聚类信息
    avg_smart_score DECIMAL(10, 6) DEFAULT 0,
    suggested_notional DECIMAL(18, 6) DEFAULT 0,
    status VARCHAR(50) DEFAULT 'NEW',  -- NEW/ORDERED/CANCELLED/EXPIRED
    expired_at TIMESTAMPTZ,
    raw_data JSONB,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_signals_status ON signals(status, window_end_ts DESC);
CREATE INDEX IF NOT EXISTS idx_signals_market ON signals(market_id, window_end_ts DESC);
CREATE INDEX IF NOT EXISTS idx_signals_created ON signals(created_at DESC);

-- ============================================
-- 8. orders - 订单
-- ============================================
CREATE TABLE IF NOT EXISTS orders (
    order_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    client_order_id VARCHAR(255) UNIQUE NOT NULL,  -- sig:{signal_id}:v1 (幂等核心)
    signal_id VARCHAR(255),
    market_id VARCHAR(255) NOT NULL,
    outcome_id VARCHAR(255),
    side VARCHAR(10) NOT NULL,  -- BUY/SELL
    order_type VARCHAR(50) DEFAULT 'LIMIT',
    price DECIMAL(18, 8) DEFAULT 0,
    size DECIMAL(18, 8) DEFAULT 0,
    notional DECIMAL(18, 6) DEFAULT 0,
    status VARCHAR(50) DEFAULT 'NEW',  -- NEW/PLACED/PARTIAL/FILLED/CANCELLED/FAILED
    exchange_order_id VARCHAR(255),
    filled_size DECIMAL(18, 8) DEFAULT 0,
    avg_fill_price DECIMAL(18, 8) DEFAULT 0,
    is_dry_run BOOLEAN DEFAULT true,
    error_message TEXT,
    retry_count INTEGER DEFAULT 0,
    placed_at TIMESTAMPTZ,
    filled_at TIMESTAMPTZ,
    raw_data JSONB,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_orders_signal ON orders(signal_id);
CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status);
CREATE INDEX IF NOT EXISTS idx_orders_market ON orders(market_id);
CREATE INDEX IF NOT EXISTS idx_orders_created ON orders(created_at DESC);

-- ============================================
-- 9. fills - 成交
-- ============================================
CREATE TABLE IF NOT EXISTS fills (
    fill_id VARCHAR(255) PRIMARY KEY,  -- hash(order_id+fill_ts+price+size) or exchange fill_id
    order_id UUID NOT NULL REFERENCES orders(order_id),
    price DECIMAL(18, 8) NOT NULL,
    size DECIMAL(18, 8) NOT NULL,
    notional DECIMAL(18, 6) DEFAULT 0,
    fee DECIMAL(18, 6) DEFAULT 0,
    ts TIMESTAMPTZ NOT NULL,
    tx_hash VARCHAR(255),
    raw_data JSONB,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_fills_order ON fills(order_id, ts);
CREATE INDEX IF NOT EXISTS idx_fills_ts ON fills(ts DESC);

-- ============================================
-- 10. positions - 持仓
-- ============================================
CREATE TABLE IF NOT EXISTS positions (
    position_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    market_id VARCHAR(255) NOT NULL,
    outcome_id VARCHAR(255),
    net_size DECIMAL(18, 8) DEFAULT 0,
    avg_entry_price DECIMAL(18, 8) DEFAULT 0,
    total_cost DECIMAL(18, 6) DEFAULT 0,
    unrealized_pnl DECIMAL(18, 6) DEFAULT 0,
    realized_pnl DECIMAL(18, 6) DEFAULT 0,
    last_signal_id VARCHAR(255),
    entry_ts TIMESTAMPTZ,
    last_update_ts TIMESTAMPTZ DEFAULT NOW(),
    status VARCHAR(50) DEFAULT 'OPEN',  -- OPEN/CLOSED
    raw_data JSONB,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE(market_id, outcome_id)
);

CREATE INDEX IF NOT EXISTS idx_positions_status ON positions(status);
CREATE INDEX IF NOT EXISTS idx_positions_market ON positions(market_id);
CREATE INDEX IF NOT EXISTS idx_positions_updated ON positions(last_update_ts DESC);

-- ============================================
-- 11. exit_actions - 离场动作
-- ============================================
CREATE TABLE IF NOT EXISTS exit_actions (
    exit_action_id VARCHAR(255) PRIMARY KEY,  -- hash(position+rule+ts_bucket)
    position_id UUID REFERENCES positions(position_id),
    market_id VARCHAR(255) NOT NULL,
    outcome_id VARCHAR(255),
    rule_type VARCHAR(50) NOT NULL,  -- RESONANCE/TIME/RISK
    rule_detail JSONB,
    action_type VARCHAR(50) NOT NULL,  -- REDUCE/CLOSE
    target_size DECIMAL(18, 8) DEFAULT 0,
    status VARCHAR(50) DEFAULT 'PENDING',  -- PENDING/EXECUTING/COMPLETED/FAILED
    order_id UUID REFERENCES orders(order_id),
    triggered_at TIMESTAMPTZ DEFAULT NOW(),
    completed_at TIMESTAMPTZ,
    raw_data JSONB,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_exit_actions_position ON exit_actions(position_id);
CREATE INDEX IF NOT EXISTS idx_exit_actions_status ON exit_actions(status);

-- ============================================
-- 12. pnl_snapshots - 盈亏快照
-- ============================================
CREATE TABLE IF NOT EXISTS pnl_snapshots (
    as_of_ts TIMESTAMPTZ PRIMARY KEY,
    equity DECIMAL(18, 6) DEFAULT 0,
    realized_pnl DECIMAL(18, 6) DEFAULT 0,
    unrealized_pnl DECIMAL(18, 6) DEFAULT 0,
    total_pnl DECIMAL(18, 6) DEFAULT 0,
    position_count INTEGER DEFAULT 0,
    signal_count INTEGER DEFAULT 0,
    order_count INTEGER DEFAULT 0,
    fill_count INTEGER DEFAULT 0,
    win_count INTEGER DEFAULT 0,
    loss_count INTEGER DEFAULT 0,
    win_rate DECIMAL(10, 6) DEFAULT 0,
    by_market JSONB,   -- {market_id: {pnl, count, ...}}
    by_signal JSONB,   -- {signal_id: {pnl, ...}}
    by_tier JSONB,     -- {S: {pnl, ...}, A: {...}, B: {...}}
    daily_report JSONB,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_pnl_snapshots_ts ON pnl_snapshots(as_of_ts DESC);

-- ============================================
-- 13. notifications_log - 通知日志
-- ============================================
CREATE TABLE IF NOT EXISTS notifications_log (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    notification_type VARCHAR(50) NOT NULL,  -- SIGNAL/ORDER/FILL/RISK/DAILY
    channel VARCHAR(50) NOT NULL,  -- wecom/email/...
    payload_hash VARCHAR(255),  -- 幂等去重
    payload JSONB NOT NULL,
    status VARCHAR(50) DEFAULT 'PENDING',  -- PENDING/SENT/FAILED
    retry_count INTEGER DEFAULT 0,
    error_message TEXT,
    sent_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE(payload_hash, channel)
);

CREATE INDEX IF NOT EXISTS idx_notifications_type ON notifications_log(notification_type);
CREATE INDEX IF NOT EXISTS idx_notifications_status ON notifications_log(status);
CREATE INDEX IF NOT EXISTS idx_notifications_created ON notifications_log(created_at DESC);

-- ============================================
-- 14. service_cursors - 服务游标 (断点续跑)
-- ============================================
CREATE TABLE IF NOT EXISTS service_cursors (
    service_name VARCHAR(255) NOT NULL,
    cursor_key VARCHAR(255) NOT NULL,
    cursor_value TEXT,  -- JSON or string
    cursor_ts TIMESTAMPTZ,
    metadata JSONB,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW(),
    PRIMARY KEY (service_name, cursor_key)
);

CREATE INDEX IF NOT EXISTS idx_service_cursors_updated ON service_cursors(updated_at DESC);

-- ============================================
-- 15. wallet_round_trips - 钱包往返交易 (用于持仓周期统计)
-- ============================================
CREATE TABLE IF NOT EXISTS wallet_round_trips (
    round_trip_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    wallet_id VARCHAR(255) NOT NULL,
    market_id VARCHAR(255) NOT NULL,
    outcome_id VARCHAR(255),
    entry_ts TIMESTAMPTZ NOT NULL,
    exit_ts TIMESTAMPTZ,
    hold_time_seconds DECIMAL(18, 2) DEFAULT 0,
    entry_price DECIMAL(18, 8) DEFAULT 0,
    exit_price DECIMAL(18, 8) DEFAULT 0,
    size DECIMAL(18, 8) DEFAULT 0,
    pnl DECIMAL(18, 6) DEFAULT 0,
    roi DECIMAL(10, 6) DEFAULT 0,
    is_flip BOOLEAN DEFAULT false,  -- 快速反手
    raw_data JSONB,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_round_trips_wallet ON wallet_round_trips(wallet_id, entry_ts DESC);
CREATE INDEX IF NOT EXISTS idx_round_trips_market ON wallet_round_trips(market_id);

-- ============================================
-- Update trigger for updated_at
-- ============================================
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ language 'plpgsql';

-- Apply trigger to tables with updated_at
DO $$
DECLARE
    t text;
BEGIN
    FOR t IN 
        SELECT table_name 
        FROM information_schema.columns 
        WHERE column_name = 'updated_at' 
        AND table_schema = 'public'
    LOOP
        EXECUTE format('
            DROP TRIGGER IF EXISTS update_%s_updated_at ON %s;
            CREATE TRIGGER update_%s_updated_at
            BEFORE UPDATE ON %s
            FOR EACH ROW
            EXECUTE FUNCTION update_updated_at_column();
        ', t, t, t, t);
    END LOOP;
END;
$$;
