"""
WeChat Work (企业微信) Notification Channel
"""

import os
from typing import Any, Optional

import httpx

from libs.logging import get_logger

logger = get_logger(__name__)


class WecomChannel:
    """
    WeChat Work webhook notification channel.
    
    Supports markdown and text messages.
    """
    
    def __init__(
        self,
        webhook_url: Optional[str] = None,
        timeout: float = 10.0,
    ):
        """
        Initialize channel.
        
        Args:
            webhook_url: Webhook URL
            timeout: Request timeout
        """
        self.webhook_url = webhook_url
        self.timeout = timeout
    
    def send_markdown(
        self,
        content: str,
        mentioned_list: Optional[list[str]] = None,
    ) -> bool:
        """
        Send markdown message.
        
        Args:
            content: Markdown content
            mentioned_list: List of user IDs to mention
        
        Returns:
            True if sent successfully
        """
        if not self.webhook_url:
            logger.warning("wecom_webhook_not_configured")
            return False
        
        payload = {
            "msgtype": "markdown",
            "markdown": {
                "content": content,
            }
        }
        
        if mentioned_list:
            payload["markdown"]["mentioned_list"] = mentioned_list
        
        return self._send(payload)
    
    def send_text(
        self,
        content: str,
        mentioned_list: Optional[list[str]] = None,
    ) -> bool:
        """
        Send text message.
        
        Args:
            content: Text content
            mentioned_list: List of user IDs to mention
        
        Returns:
            True if sent successfully
        """
        if not self.webhook_url:
            logger.warning("wecom_webhook_not_configured")
            return False
        
        payload = {
            "msgtype": "text",
            "text": {
                "content": content,
            }
        }
        
        if mentioned_list:
            payload["text"]["mentioned_list"] = mentioned_list
        
        return self._send(payload)
    
    def _send(self, payload: dict[str, Any]) -> bool:
        """
        Send payload to webhook.
        
        Args:
            payload: Message payload
        
        Returns:
            True if successful
        """
        try:
            response = httpx.post(
                self.webhook_url,
                json=payload,
                timeout=self.timeout,
            )
            
            data = response.json()
            
            if data.get("errcode") == 0:
                logger.debug("wecom_message_sent")
                return True
            else:
                logger.error(
                    "wecom_send_error",
                    errcode=data.get("errcode"),
                    errmsg=data.get("errmsg"),
                )
                return False
                
        except Exception as e:
            logger.error("wecom_send_exception", error=str(e))
            return False
    
    @staticmethod
    def format_signal_message(
        signal_id: str,
        market_id: str,
        side: str,
        wallet_count: int,
        suggested_notional: float,
    ) -> str:
        """
        Format signal notification message.
        
        Args:
            Various signal details
        
        Returns:
            Formatted markdown string
        """
        emoji = "🟢" if side == "BUY" else "🔴"
        
        return f"""## {emoji} 新信号触发
        
**Signal ID**: `{signal_id[:16]}...`
**市场**: `{market_id[:32]}...`
**方向**: {side}
**聪明钱数量**: {wallet_count}
**建议金额**: ${suggested_notional:.2f}
"""
    
    @staticmethod
    def format_order_message(
        order_id: str,
        signal_id: str,
        status: str,
        filled_size: float,
        is_dry_run: bool,
    ) -> str:
        """Format order notification message."""
        mode = "🧪 DRY RUN" if is_dry_run else "💰 LIVE"
        
        return f"""## 📋 订单更新 {mode}

**Order ID**: `{order_id[:16]}...`
**Signal**: `{signal_id[:16]}...`
**状态**: {status}
**成交量**: {filled_size:.4f}
"""
    
    @staticmethod
    def format_risk_message(
        rule_type: str,
        market_id: str,
        detail: dict[str, Any],
    ) -> str:
        """Format risk alert message."""
        return f"""## ⚠️ 风控告警

**类型**: {rule_type}
**市场**: `{market_id[:32]}...`
**详情**: {detail}
"""
    
    @staticmethod
    def format_daily_report(report: dict[str, Any]) -> str:
        """Format daily report message."""
        summary = report.get("summary", {})
        
        return f"""## 📊 每日报告 - {report.get('date', 'N/A')}

### 交易统计
- 信号数: {summary.get('signals_generated', 0)}
- 订单数: {summary.get('orders_placed', 0)}
- 成交数: {summary.get('fills_executed', 0)}
- 持仓数: {summary.get('positions_open', 0)}

### 盈亏统计
- 已实现盈亏: ${summary.get('realized_pnl', 0):.2f}
- 未实现盈亏: ${summary.get('unrealized_pnl', 0):.2f}
- **总盈亏**: ${summary.get('total_pnl', 0):.2f}
- 今日变化: ${summary.get('daily_pnl_change', 0):.2f}
"""
