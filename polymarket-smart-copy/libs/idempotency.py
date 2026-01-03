"""
Idempotency key generation utilities.

All idempotency keys are deterministic hashes that ensure:
- Same input always produces same key
- Collision probability is negligible
- Keys are URL-safe and database-friendly
"""

import hashlib
import json
from datetime import datetime
from decimal import Decimal
from typing import Any, Optional, Union


def _normalize_value(value: Any) -> str:
    """Normalize a value to string for hashing."""
    if value is None:
        return "null"
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(float(value))
    if isinstance(value, float):
        return f"{value:.8f}"
    if isinstance(value, (list, tuple)):
        return json.dumps([_normalize_value(v) for v in sorted(value)])
    if isinstance(value, dict):
        return json.dumps({k: _normalize_value(v) for k, v in sorted(value.items())})
    return str(value)


def _compute_hash(*args: Any, prefix: str = "") -> str:
    """
    Compute a deterministic hash from arguments.
    
    Args:
        *args: Values to hash
        prefix: Optional prefix for the hash
    
    Returns:
        64-character hex hash string
    """
    data = "|".join(_normalize_value(arg) for arg in args)
    hash_bytes = hashlib.sha256(data.encode("utf-8")).hexdigest()
    
    if prefix:
        return f"{prefix}:{hash_bytes[:32]}"
    return hash_bytes[:32]


def make_event_id(
    wallet_id: str,
    market_id: str,
    side: str,
    price: Union[Decimal, float, str],
    size: Union[Decimal, float, str],
    ts: datetime,
    tx_hash: Optional[str] = None,
) -> str:
    """
    Generate idempotent event_id for wallet trade events.
    
    Formula: hash(wallet_id + market_id + side + price + size + ts + tx_hash)
    
    Args:
        wallet_id: Wallet address
        market_id: Market identifier
        side: BUY or SELL
        price: Trade price
        size: Trade size
        ts: Trade timestamp
        tx_hash: Optional transaction hash
    
    Returns:
        Event ID string
    """
    return _compute_hash(
        wallet_id,
        market_id,
        side.upper(),
        price,
        size,
        ts,
        tx_hash or "",
        prefix="evt"
    )


def make_signal_id(
    market_id: str,
    outcome_id: Optional[str],
    side: str,
    window_start_ts: datetime,
    wallet_ids: list[str],
) -> str:
    """
    Generate idempotent signal_id for copy signals.
    
    Formula: hash(signal_key + floor(ts/window) + sorted(wallet_ids))
    
    Args:
        market_id: Market identifier
        outcome_id: Outcome identifier (can be None)
        side: BUY or SELL
        window_start_ts: Window start timestamp
        wallet_ids: List of wallet addresses (will be sorted)
    
    Returns:
        Signal ID string
    """
    # Sort wallet IDs for deterministic hashing
    sorted_wallets = sorted(set(wallet_ids))
    
    return _compute_hash(
        market_id,
        outcome_id or "",
        side.upper(),
        window_start_ts,
        sorted_wallets,
        prefix="sig"
    )


def make_client_order_id(signal_id: str, version: int = 1) -> str:
    """
    Generate idempotent client_order_id for orders.
    
    Formula: sig:{signal_id}:v{version}
    
    Args:
        signal_id: Signal identifier
        version: Order version (for retries with different params)
    
    Returns:
        Client order ID string
    """
    # Remove prefix if present
    clean_signal_id = signal_id.replace("sig:", "")
    return f"sig:{clean_signal_id}:v{version}"


def make_fill_id(
    order_id: str,
    fill_ts: datetime,
    price: Union[Decimal, float, str],
    size: Union[Decimal, float, str],
    exchange_fill_id: Optional[str] = None,
) -> str:
    """
    Generate idempotent fill_id for trade fills.
    
    If exchange provides fill_id, use that. Otherwise compute hash.
    
    Args:
        order_id: Internal order ID
        fill_ts: Fill timestamp
        price: Fill price
        size: Fill size
        exchange_fill_id: Optional fill ID from exchange
    
    Returns:
        Fill ID string
    """
    if exchange_fill_id:
        return f"exch:{exchange_fill_id}"
    
    return _compute_hash(
        order_id,
        fill_ts,
        price,
        size,
        prefix="fill"
    )


def make_exit_action_id(
    position_id: str,
    rule_type: str,
    ts_bucket: datetime,
    bucket_seconds: int = 300,
) -> str:
    """
    Generate idempotent exit_action_id.
    
    Formula: hash(position + rule + ts_bucket)
    
    Args:
        position_id: Position identifier
        rule_type: Exit rule type (RESONANCE/TIME/RISK)
        ts_bucket: Timestamp (will be bucketed)
        bucket_seconds: Bucket size in seconds (default 5 min)
    
    Returns:
        Exit action ID string
    """
    # Bucket the timestamp to prevent duplicate exits within window
    bucket_ts = datetime.fromtimestamp(
        (int(ts_bucket.timestamp()) // bucket_seconds) * bucket_seconds
    )
    
    return _compute_hash(
        position_id,
        rule_type.upper(),
        bucket_ts,
        prefix="exit"
    )


def make_notification_hash(
    notification_type: str,
    payload: dict[str, Any],
) -> str:
    """
    Generate hash for notification deduplication.
    
    Args:
        notification_type: Type of notification
        payload: Notification payload
    
    Returns:
        Payload hash string
    """
    # Exclude timestamp-like fields that change but don't affect content
    stable_payload = {
        k: v for k, v in payload.items()
        if k not in ("timestamp", "created_at", "sent_at")
    }
    
    return _compute_hash(
        notification_type,
        stable_payload,
        prefix="notif"
    )


def make_round_trip_id(
    wallet_id: str,
    market_id: str,
    outcome_id: Optional[str],
    entry_ts: datetime,
) -> str:
    """
    Generate ID for round trip record.
    
    Args:
        wallet_id: Wallet address
        market_id: Market identifier
        outcome_id: Outcome identifier
        entry_ts: Entry timestamp
    
    Returns:
        Round trip ID string
    """
    return _compute_hash(
        wallet_id,
        market_id,
        outcome_id or "",
        entry_ts,
        prefix="rt"
    )
