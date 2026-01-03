"""
Rate limiting utilities with token bucket algorithm and concurrency control.

Supports per-endpoint rate limits aligned with Polymarket API limits.
"""

import asyncio
import time
from dataclasses import dataclass, field
from threading import Lock
from typing import Any, Optional

from libs.logging import get_logger

logger = get_logger(__name__)


@dataclass
class RateLimitConfig:
    """Rate limit configuration."""
    window_seconds: int = 10  # Window size (aligned with Polymarket)
    max_requests: int = 100   # Max requests per window
    burst: int = 20           # Burst allowance
    max_concurrency: int = 10 # Max concurrent requests


class TokenBucket:
    """
    Token bucket rate limiter.
    
    Supports "per N seconds" quota style aligned with Polymarket limits.
    """
    
    def __init__(
        self,
        window_seconds: int = 10,
        max_requests: int = 100,
        burst: int = 20,
    ):
        """
        Initialize token bucket.
        
        Args:
            window_seconds: Time window in seconds
            max_requests: Max tokens per window
            burst: Max tokens that can accumulate
        """
        self.window_seconds = window_seconds
        self.max_requests = max_requests
        self.burst = min(burst, max_requests)
        
        # Calculate refill rate
        self.tokens_per_second = max_requests / window_seconds
        
        # Current state
        self._tokens = float(burst)
        self._last_refill = time.monotonic()
        self._lock = Lock()
    
    def _refill(self) -> None:
        """Refill tokens based on elapsed time."""
        now = time.monotonic()
        elapsed = now - self._last_refill
        
        # Add tokens for elapsed time
        new_tokens = elapsed * self.tokens_per_second
        self._tokens = min(self.burst, self._tokens + new_tokens)
        self._last_refill = now
    
    def acquire(self, tokens: int = 1, blocking: bool = True) -> bool:
        """
        Acquire tokens from the bucket.
        
        Args:
            tokens: Number of tokens to acquire
            blocking: If True, wait until tokens available
        
        Returns:
            True if tokens acquired, False otherwise
        """
        with self._lock:
            self._refill()
            
            if self._tokens >= tokens:
                self._tokens -= tokens
                return True
            
            if not blocking:
                return False
            
            # Calculate wait time
            needed = tokens - self._tokens
            wait_time = needed / self.tokens_per_second
            
        # Wait outside lock
        time.sleep(wait_time)
        
        # Try again
        with self._lock:
            self._refill()
            if self._tokens >= tokens:
                self._tokens -= tokens
                return True
            return False
    
    def get_wait_time(self, tokens: int = 1) -> float:
        """Get time to wait for tokens to be available."""
        with self._lock:
            self._refill()
            
            if self._tokens >= tokens:
                return 0.0
            
            needed = tokens - self._tokens
            return needed / self.tokens_per_second
    
    @property
    def available_tokens(self) -> float:
        """Get currently available tokens."""
        with self._lock:
            self._refill()
            return self._tokens


class AsyncTokenBucket:
    """Async version of token bucket."""
    
    def __init__(
        self,
        window_seconds: int = 10,
        max_requests: int = 100,
        burst: int = 20,
    ):
        self.window_seconds = window_seconds
        self.max_requests = max_requests
        self.burst = min(burst, max_requests)
        self.tokens_per_second = max_requests / window_seconds
        
        self._tokens = float(burst)
        self._last_refill = time.monotonic()
        self._lock = asyncio.Lock()
    
    async def _refill(self) -> None:
        """Refill tokens based on elapsed time."""
        now = time.monotonic()
        elapsed = now - self._last_refill
        new_tokens = elapsed * self.tokens_per_second
        self._tokens = min(self.burst, self._tokens + new_tokens)
        self._last_refill = now
    
    async def acquire(self, tokens: int = 1) -> bool:
        """Acquire tokens, waiting if necessary."""
        async with self._lock:
            await self._refill()
            
            if self._tokens >= tokens:
                self._tokens -= tokens
                return True
            
            # Calculate and wait
            needed = tokens - self._tokens
            wait_time = needed / self.tokens_per_second
        
        await asyncio.sleep(wait_time)
        
        async with self._lock:
            await self._refill()
            if self._tokens >= tokens:
                self._tokens -= tokens
                return True
            return False


class ConcurrencyLimiter:
    """Limit concurrent operations using semaphore."""
    
    def __init__(self, max_concurrency: int = 10):
        self.max_concurrency = max_concurrency
        self._semaphore = asyncio.Semaphore(max_concurrency)
        self._sync_lock = Lock()
        self._active_count = 0
    
    async def __aenter__(self):
        await self._semaphore.acquire()
        return self
    
    async def __aexit__(self, *args):
        self._semaphore.release()
    
    def __enter__(self):
        with self._sync_lock:
            while self._active_count >= self.max_concurrency:
                time.sleep(0.01)
            self._active_count += 1
        return self
    
    def __exit__(self, *args):
        with self._sync_lock:
            self._active_count -= 1


@dataclass
class RateLimiter:
    """
    Combined rate limiter with token bucket and concurrency control.
    
    Usage:
        limiter = RateLimiter(
            window_seconds=10,
            max_requests=200,
            burst=30,
            max_concurrency=15
        )
        
        with limiter:
            response = client.get(url)
    """
    
    window_seconds: int = 10
    max_requests: int = 100
    burst: int = 20
    max_concurrency: int = 10
    name: str = "default"
    
    _bucket: TokenBucket = field(init=False)
    _concurrency: ConcurrencyLimiter = field(init=False)
    _lock: Lock = field(init=False, default_factory=Lock)
    
    def __post_init__(self):
        self._bucket = TokenBucket(
            window_seconds=self.window_seconds,
            max_requests=self.max_requests,
            burst=self.burst,
        )
        self._concurrency = ConcurrencyLimiter(self.max_concurrency)
    
    def acquire(self) -> bool:
        """Acquire rate limit slot."""
        return self._bucket.acquire(tokens=1, blocking=True)
    
    def __enter__(self):
        self._concurrency.__enter__()
        self.acquire()
        return self
    
    def __exit__(self, *args):
        self._concurrency.__exit__(*args)
    
    async def __aenter__(self):
        await self._concurrency.__aenter__()
        # Use sync bucket for now
        self._bucket.acquire(tokens=1, blocking=True)
        return self
    
    async def __aexit__(self, *args):
        await self._concurrency.__aexit__(*args)
    
    def get_stats(self) -> dict[str, Any]:
        """Get rate limiter statistics."""
        return {
            "name": self.name,
            "available_tokens": self._bucket.available_tokens,
            "max_requests_per_window": self.max_requests,
            "window_seconds": self.window_seconds,
            "max_concurrency": self.max_concurrency,
        }


class RateLimiterRegistry:
    """Registry for multiple rate limiters by endpoint."""
    
    def __init__(self):
        self._limiters: dict[str, RateLimiter] = {}
        self._lock = Lock()
    
    def register(
        self,
        name: str,
        window_seconds: int = 10,
        max_requests: int = 100,
        burst: int = 20,
        max_concurrency: int = 10,
    ) -> RateLimiter:
        """Register a new rate limiter."""
        with self._lock:
            if name not in self._limiters:
                self._limiters[name] = RateLimiter(
                    window_seconds=window_seconds,
                    max_requests=max_requests,
                    burst=burst,
                    max_concurrency=max_concurrency,
                    name=name,
                )
            return self._limiters[name]
    
    def get(self, name: str) -> Optional[RateLimiter]:
        """Get rate limiter by name."""
        return self._limiters.get(name)
    
    def get_or_create(
        self,
        name: str,
        config: Optional[RateLimitConfig] = None,
    ) -> RateLimiter:
        """Get existing limiter or create with config."""
        with self._lock:
            if name not in self._limiters:
                cfg = config or RateLimitConfig()
                self._limiters[name] = RateLimiter(
                    window_seconds=cfg.window_seconds,
                    max_requests=cfg.max_requests,
                    burst=cfg.burst,
                    max_concurrency=cfg.max_concurrency,
                    name=name,
                )
            return self._limiters[name]


# Global registry
_registry = RateLimiterRegistry()


def get_rate_limiter(
    name: str,
    config: Optional[RateLimitConfig] = None,
) -> RateLimiter:
    """Get or create a rate limiter by name."""
    return _registry.get_or_create(name, config)


# Pre-configured limiters for Polymarket APIs
def get_gamma_api_limiter() -> RateLimiter:
    """Get rate limiter for Gamma API (300/10s)."""
    return get_rate_limiter(
        "gamma_api",
        RateLimitConfig(
            window_seconds=10,
            max_requests=300,
            burst=50,
            max_concurrency=20,
        )
    )


def get_data_api_limiter() -> RateLimiter:
    """Get rate limiter for Data API (200/10s)."""
    return get_rate_limiter(
        "data_api",
        RateLimitConfig(
            window_seconds=10,
            max_requests=200,
            burst=30,
            max_concurrency=15,
        )
    )


def get_clob_api_limiter() -> RateLimiter:
    """Get rate limiter for CLOB API (100/10s)."""
    return get_rate_limiter(
        "clob_api",
        RateLimitConfig(
            window_seconds=10,
            max_requests=100,
            burst=20,
            max_concurrency=10,
        )
    )
