"""
Exit Manager Service

Manages position exits with multiple rules:
- Resonance exit: K-of-N smart wallets exiting
- Time exit: Max hold time or idle timeout
- Risk exit: Stop loss, liquidity, consecutive failures
"""

from services.exit_manager.service import ExitManagerService

__all__ = ["ExitManagerService"]
