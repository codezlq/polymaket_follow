# Polymarket Smart Copy Trading System

聪明钱挖掘与跟单系统 - 专注于 Polymarket CRYPTO 板块

## 系统架构

```
┌─────────────────────────────────────────────────────────────────┐
│                        数据采集层                                 │
├─────────────────┬─────────────────┬─────────────────────────────┤
│ market_analyzer │ profit_wallet   │ wallet_feature_builder      │
│ (Gamma API)     │ _extractor      │ (13维指标+持仓周期+copytrap) │
│                 │ (Data API)      │                              │
└────────┬────────┴────────┬────────┴──────────────┬──────────────┘
         │                  │                        │
         ▼                  ▼                        ▼
┌─────────────────────────────────────────────────────────────────┐
│                       智能钱包评分层                              │
│                    smart_wallet_scorer                           │
│              (硬过滤 + 资金量偏置修复 + Tier分级)                  │
└───────────────────────────┬─────────────────────────────────────┘
                            │
                            ▼
┌─────────────────────────────────────────────────────────────────┐
│                       信号监控与聚合                              │
├─────────────────────────┬───────────────────────────────────────┤
│    signal_watcher       │        signal_aggregator              │
│  (轮询聪明钱交易事件)     │    (5-of-N within 10min 聚合)         │
└────────────┬────────────┴───────────────────┬───────────────────┘
             │                                  │
             │         Redis Streams            │
             └─────────────┬────────────────────┘
                           ▼
┌─────────────────────────────────────────────────────────────────┐
│                        执行与风控层                               │
├─────────────────────────┬───────────────────────────────────────┤
│    order_executor       │        exit_manager                    │
│  (下单+幂等+状态跟踪)     │  (共振离场+时间离场+风控离场)           │
└────────────┬────────────┴───────────────────┬───────────────────┘
             │                                  │
             ▼                                  ▼
┌─────────────────────────────────────────────────────────────────┐
│                        统计与推送层                               │
├─────────────────────────┬───────────────────────────────────────┤
│    pnl_reporter         │        notifier                        │
│  (全链路PnL归因)         │  (企业微信Webhook)                      │
└─────────────────────────┴───────────────────────────────────────┘
```

## 功能特性

### ✅ 已实现
- 13维聪明钱评分指标（含资金量偏置修复）
- 持仓周期统计（median_hold_time/avg_hold_time/flip_rate）
- 割跟单系数检测（copytrap_coeff）
- N-of-M within Δt 信号聚合（默认 5-of-M within 10min）
- 钱包分身去重（wallet_cluster）
- 完整幂等设计（event_id/signal_id/client_order_id/fill_id）
- 断点续跑（service_cursors）
- 限速控制（Token Bucket + Concurrency）
- 离场规则（共振/时间/风控）
- 全链路PnL归因统计

### 🔧 默认配置
- **dry_run: true** - MVP阶段默认不真实下单
- 信号窗口: 10分钟
- 信号阈值: 5个聪明钱
- 固定下单金额: 100 USDC
- 最小跟单金额: 20 USDC
- 最大滑点: 50 bps (0.5%)

## 快速开始

### 1. 环境准备

```bash
# 克隆仓库
git clone <repo_url>
cd polymarket-smart-copy

# 创建虚拟环境
python -m venv venv
source venv/bin/activate  # Linux/Mac
# or: venv\Scripts\activate  # Windows

# 安装依赖
pip install -r requirements.txt
```

### 2. 配置

```bash
# 复制环境变量模板
cp .env.example .env

# 编辑 .env 文件，填入必要的配置
# - DATABASE_URL
# - REDIS_URL
# - PRIVATE_KEY (仅真实交易需要)
# - WECOM_WEBHOOK_* (通知)
```

### 3. 启动基础设施

```bash
# 使用 Docker Compose 启动 PostgreSQL 和 Redis
docker-compose up -d

# 等待服务就绪
docker-compose ps
```

### 4. 初始化数据库

```bash
# 数据库 schema 会在 PostgreSQL 启动时自动应用
# 如需手动执行:
psql $DATABASE_URL -f schema.sql
```

### 5. 运行服务

```bash
# 方式1: 单独运行各服务
python -m services.market_analyzer.main
python -m services.profit_wallet_extractor.main
python -m services.wallet_feature_builder.main
python -m services.smart_wallet_scorer.main
python -m services.signal_watcher.main
python -m services.signal_aggregator.main
python -m services.order_executor.main
python -m services.exit_manager.main
python -m services.pnl_reporter.main
python -m services.notifier.main

# 方式2: 使用 supervisor 或 systemd 管理
# (详见 deployment/ 目录)
```

## 目录结构

```
polymarket-smart-copy/
├── README.md
├── docker-compose.yml
├── .env.example
├── config.yaml
├── schema.sql
├── requirements.txt
├── libs/                           # 公共库
│   ├── __init__.py
│   ├── db.py                       # 数据库连接
│   ├── models.py                   # ORM 模型
│   ├── schemas.py                  # Pydantic DTOs
│   ├── idempotency.py              # 幂等键生成
│   ├── rate_limit.py               # 限速控制
│   ├── http_client.py              # HTTP 客户端
│   ├── cursor_store.py             # 断点续跑
│   ├── redis_client.py             # Redis 客户端
│   ├── logging.py                  # 结构化日志
│   ├── time_utils.py               # 时间工具
│   └── utils.py                    # 通用工具
├── services/                        # 业务服务
│   ├── market_analyzer/            # B1: 市场发现
│   ├── profit_wallet_extractor/    # B2: 盈利钱包提取
│   ├── wallet_feature_builder/     # B3: 特征计算
│   │   └── calculators/            # 计算器
│   │       ├── metrics_13.py       # 13维指标
│   │       ├── hold_metrics.py     # 持仓周期
│   │       ├── copytrap.py         # 割跟单检测
│   │       └── roundtrip_rebuild.py
│   ├── smart_wallet_scorer/        # B4: 聪明钱评分
│   ├── signal_watcher/             # B5: 交易监控
│   ├── signal_aggregator/          # B6: 信号聚合
│   ├── order_executor/             # B7: 订单执行
│   ├── exit_manager/               # B8: 离场管理
│   ├── pnl_reporter/               # B9: PnL统计
│   └── notifier/                   # B9: 消息推送
│       └── channels/
│           └── wecom.py            # 企业微信
└── tests/                           # 测试
    ├── test_idempotency.py
    ├── test_metrics_13.py
    ├── test_copytrap.py
    └── test_signal_aggregation.py
```

## 数据库表

| 表名 | 说明 | 幂等键 |
|------|------|--------|
| markets | 市场信息 | market_id (PK) |
| wallet_market_pnl | 钱包市场盈亏 | (wallet_id, market_id) (PK) |
| profit_wallet_pool | 盈利钱包池 | wallet_id (PK) |
| wallet_features_daily | 每日特征 | (wallet_id, as_of_date) (PK) |
| smart_wallets | 聪明钱库 | wallet_id (PK) |
| wallet_trade_events | 交易事件 | event_id (PK) |
| signals | 跟单信号 | signal_id (PK) |
| orders | 订单 | client_order_id (UNIQUE) |
| fills | 成交 | fill_id (PK) |
| positions | 持仓 | (market_id, outcome_id) (UNIQUE) |
| exit_actions | 离场动作 | exit_action_id (PK) |
| pnl_snapshots | 盈亏快照 | as_of_ts (PK) |
| notifications_log | 通知日志 | (payload_hash, channel) (UNIQUE) |
| service_cursors | 服务游标 | (service_name, cursor_key) (PK) |

## API 端点

系统使用 Polymarket 官方 API：

| API | Base URL | 用途 | 限速 |
|-----|----------|------|------|
| Gamma API | https://gamma-api.polymarket.com | 市场发现 | 300/10s |
| Data API | https://data-api.polymarket.com | 交易数据 | 200/10s |
| CLOB API | https://clob.polymarket.com | 交易执行 | 100/10s |

## 13维评分指标

| # | 指标 | 满分 | 说明 |
|---|------|------|------|
| 1 | win_rate_30d | 1.0 | 30天胜率 |
| 2 | profit_7d | 1.0 | 7天盈利（阈值50k，含log/pct修复） |
| 3 | profit_30d | 1.0 | 30天盈利（阈值100k，含log/pct修复） |
| 4 | avg_profit_per_buy | 1.0 | 每次买入利润均值 + ROI修复 + penalty |
| 5 | avg_profit_per_sell | 1.0 | 每次卖出利润均值 |
| 6 | style | 1.0 | 买卖风格（ratio > 1.5才有分） |
| 7 | total_profit | 1.0 | 总盈利（含log/pct修复） |
| 8-10 | profit_top1/5/10_ratio | 各0.166 | 盈利集中度 |
| 11-13 | loss_top1/5/10_ratio | 各0.166 | 亏损集中度 |

## 硬过滤规则

```yaml
filters:
  hard_filter:
    min_markets_30d: 5          # 最少参与市场数
    min_trades_30d: 20          # 最少交易次数
    min_median_hold_seconds: 300 # 最小持仓周期（5分钟）
    max_flip_rate: 0.3          # 最大反手率
    reject_copytrap_gt: 0       # copytrap > 0 即淘汰
    max_top1_concentration: 0.75 # 最大单市场集中度
```

## 开发

```bash
# 格式化代码
black .
isort .

# 类型检查
mypy .

# Lint
ruff check .

# 运行测试
pytest tests/ -v

# 测试覆盖率
pytest tests/ --cov=libs --cov=services --cov-report=html
```

## 注意事项

1. **dry_run 模式**：默认开启，不会真实下单。修改 `config.yaml` 中 `execution.dry_run: false` 开启真实交易。

2. **私钥安全**：生产环境请使用安全的密钥管理服务，不要直接在 .env 中存储私钥。

3. **限速配置**：已按 Polymarket 官方限速配置，请勿随意调高。

4. **幂等设计**：所有关键操作都有幂等保护，可安全重试。

5. **断点续跑**：服务重启后会自动从上次位置继续，无需担心数据丢失。

## License

MIT
