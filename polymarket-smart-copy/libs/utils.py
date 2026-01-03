"""
General utility functions.
"""

import hashlib
import json
import os
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Optional, TypeVar, Union

import yaml

T = TypeVar("T")


def load_config(
    config_path: Optional[str] = None,
    env_prefix: str = "",
) -> dict[str, Any]:
    """
    Load configuration from YAML file with environment variable interpolation.
    
    Args:
        config_path: Path to config file (defaults to config.yaml)
        env_prefix: Prefix for environment variables
    
    Returns:
        Configuration dict
    """
    if config_path is None:
        config_path = os.getenv("CONFIG_PATH", "config.yaml")
    
    path = Path(config_path)
    if not path.exists():
        return {}
    
    with open(path) as f:
        content = f.read()
    
    # Replace ${VAR} with environment variables
    import re
    
    def replace_env(match):
        var_name = match.group(1)
        return os.getenv(var_name, match.group(0))
    
    content = re.sub(r'\$\{(\w+)\}', replace_env, content)
    
    return yaml.safe_load(content) or {}


def get_config_value(
    config: dict[str, Any],
    key_path: str,
    default: T = None,
) -> T:
    """
    Get nested config value using dot notation.
    
    Args:
        config: Configuration dict
        key_path: Dot-separated path (e.g., "strategy.signal.window_seconds")
        default: Default value if not found
    
    Returns:
        Config value or default
    """
    keys = key_path.split(".")
    value = config
    
    for key in keys:
        if isinstance(value, dict) and key in value:
            value = value[key]
        else:
            return default
    
    return value


def to_decimal(
    value: Union[str, int, float, Decimal, None],
    default: Decimal = Decimal("0"),
    precision: int = 8,
) -> Decimal:
    """
    Convert value to Decimal with precision.
    
    Args:
        value: Value to convert
        default: Default if conversion fails
        precision: Decimal precision
    
    Returns:
        Decimal value
    """
    if value is None:
        return default
    
    try:
        if isinstance(value, Decimal):
            d = value
        elif isinstance(value, float):
            d = Decimal(str(value))
        else:
            d = Decimal(str(value))
        
        # Round to precision
        quantize_str = "0." + "0" * precision
        return d.quantize(Decimal(quantize_str), rounding=ROUND_HALF_UP)
    except Exception:
        return default


def safe_divide(
    numerator: Union[Decimal, float, int],
    denominator: Union[Decimal, float, int],
    default: Union[Decimal, float] = Decimal("0"),
) -> Decimal:
    """
    Safe division that returns default on divide by zero.
    
    Args:
        numerator: Numerator
        denominator: Denominator
        default: Default value if denominator is zero
    
    Returns:
        Division result or default
    """
    if denominator == 0:
        return to_decimal(default)
    return to_decimal(numerator) / to_decimal(denominator)


def clamp(
    value: Union[Decimal, float, int],
    min_val: Union[Decimal, float, int],
    max_val: Union[Decimal, float, int],
) -> Decimal:
    """
    Clamp value to range [min_val, max_val].
    
    Args:
        value: Value to clamp
        min_val: Minimum value
        max_val: Maximum value
    
    Returns:
        Clamped value
    """
    v = to_decimal(value)
    return max(to_decimal(min_val), min(to_decimal(max_val), v))


def linear_score(
    value: Union[Decimal, float],
    low: Union[Decimal, float],
    high: Union[Decimal, float],
) -> Decimal:
    """
    Linear scoring from low (score=0) to high (score=1).
    
    Args:
        value: Value to score
        low: Value at score 0
        high: Value at score 1
    
    Returns:
        Score between 0 and 1
    """
    v = to_decimal(value)
    l = to_decimal(low)
    h = to_decimal(high)
    
    if h == l:
        return Decimal("1") if v >= h else Decimal("0")
    
    score = (v - l) / (h - l)
    return clamp(score, 0, 1)


def chunk_list(lst: list[T], chunk_size: int) -> list[list[T]]:
    """
    Split list into chunks.
    
    Args:
        lst: List to chunk
        chunk_size: Size of each chunk
    
    Returns:
        List of chunks
    """
    return [lst[i:i + chunk_size] for i in range(0, len(lst), chunk_size)]


def dedupe_by_key(items: list[T], key_func) -> list[T]:
    """
    Deduplicate list by key function.
    
    Args:
        items: List of items
        key_func: Function to extract key from item
    
    Returns:
        Deduplicated list (preserves first occurrence)
    """
    seen = set()
    result = []
    
    for item in items:
        key = key_func(item)
        if key not in seen:
            seen.add(key)
            result.append(item)
    
    return result


def hash_dict(d: dict[str, Any]) -> str:
    """
    Create deterministic hash of dict.
    
    Args:
        d: Dictionary to hash
    
    Returns:
        SHA256 hash string
    """
    json_str = json.dumps(d, sort_keys=True, default=str)
    return hashlib.sha256(json_str.encode()).hexdigest()[:32]


def merge_dicts(base: dict, override: dict) -> dict:
    """
    Deep merge two dicts, with override values taking precedence.
    
    Args:
        base: Base dictionary
        override: Override dictionary
    
    Returns:
        Merged dictionary
    """
    result = base.copy()
    
    for key, value in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = merge_dicts(result[key], value)
        else:
            result[key] = value
    
    return result


def safe_json_loads(s: str, default: Any = None) -> Any:
    """
    Safely parse JSON string.
    
    Args:
        s: JSON string
        default: Default value on error
    
    Returns:
        Parsed JSON or default
    """
    try:
        return json.loads(s)
    except (json.JSONDecodeError, TypeError):
        return default


def truncate_string(s: str, max_length: int = 100, suffix: str = "...") -> str:
    """
    Truncate string to max length.
    
    Args:
        s: String to truncate
        max_length: Maximum length
        suffix: Suffix to add if truncated
    
    Returns:
        Truncated string
    """
    if len(s) <= max_length:
        return s
    return s[:max_length - len(suffix)] + suffix
