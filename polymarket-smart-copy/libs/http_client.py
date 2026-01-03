"""
HTTP client wrapper with rate limiting, retry, and tracing.

All external API requests should go through this client.
"""

import random
import time
from dataclasses import dataclass, field
from typing import Any, Optional, Union

import httpx

from libs.logging import get_logger, get_trace_id, new_trace_id
from libs.rate_limit import RateLimiter, RateLimitConfig, get_rate_limiter

logger = get_logger(__name__)


@dataclass
class RetryConfig:
    """Retry configuration."""
    max_attempts: int = 6
    base_delay_ms: int = 200
    max_delay_ms: int = 5000
    jitter: bool = True
    retry_status_codes: tuple[int, ...] = (429, 500, 502, 503, 504)


@dataclass
class HttpClientConfig:
    """HTTP client configuration."""
    base_url: str = ""
    timeout_seconds: float = 30.0
    rate_limit: Optional[RateLimitConfig] = None
    retry: RetryConfig = field(default_factory=RetryConfig)
    headers: dict[str, str] = field(default_factory=dict)


class HttpClient:
    """
    HTTP client with integrated rate limiting, retry, and tracing.
    
    Features:
    - Automatic rate limiting (token bucket + concurrency)
    - Exponential backoff with jitter for retries
    - trace_id injection in all requests
    - Structured logging for all requests
    """
    
    def __init__(
        self,
        config: Optional[HttpClientConfig] = None,
        name: str = "default",
    ):
        """
        Initialize HTTP client.
        
        Args:
            config: Client configuration
            name: Client name for rate limiter and logging
        """
        self.config = config or HttpClientConfig()
        self.name = name
        
        # Initialize rate limiter
        if self.config.rate_limit:
            self._limiter = get_rate_limiter(name, self.config.rate_limit)
        else:
            self._limiter = get_rate_limiter(name)
        
        # Initialize httpx client
        self._client = httpx.Client(
            base_url=self.config.base_url,
            timeout=self.config.timeout_seconds,
            headers=self.config.headers,
        )
    
    def _compute_backoff(self, attempt: int) -> float:
        """Compute backoff delay with optional jitter."""
        cfg = self.config.retry
        delay_ms = min(
            cfg.base_delay_ms * (2 ** attempt),
            cfg.max_delay_ms
        )
        
        if cfg.jitter:
            delay_ms = delay_ms * (0.5 + random.random())
        
        return delay_ms / 1000.0
    
    def _should_retry(self, status_code: int, attempt: int) -> bool:
        """Check if request should be retried."""
        cfg = self.config.retry
        return (
            attempt < cfg.max_attempts - 1 and
            status_code in cfg.retry_status_codes
        )
    
    def request(
        self,
        method: str,
        url: str,
        params: Optional[dict[str, Any]] = None,
        json: Optional[dict[str, Any]] = None,
        headers: Optional[dict[str, str]] = None,
        timeout: Optional[float] = None,
    ) -> httpx.Response:
        """
        Make HTTP request with rate limiting and retry.
        
        Args:
            method: HTTP method
            url: URL (relative to base_url if set)
            params: Query parameters
            json: JSON body
            headers: Additional headers
            timeout: Request timeout override
        
        Returns:
            httpx.Response object
        
        Raises:
            httpx.HTTPStatusError: For non-retryable errors
        """
        trace_id = get_trace_id() or new_trace_id()
        
        # Merge headers with trace_id
        request_headers = {
            **(self.config.headers or {}),
            **(headers or {}),
            "X-Trace-Id": trace_id,
        }
        
        attempt = 0
        last_error: Optional[Exception] = None
        
        while attempt < self.config.retry.max_attempts:
            try:
                # Acquire rate limit
                with self._limiter:
                    start_time = time.monotonic()
                    
                    response = self._client.request(
                        method=method,
                        url=url,
                        params=params,
                        json=json,
                        headers=request_headers,
                        timeout=timeout,
                    )
                    
                    elapsed = time.monotonic() - start_time
                    
                    # Log request
                    logger.info(
                        "http_request",
                        client=self.name,
                        method=method,
                        url=str(response.url),
                        status=response.status_code,
                        elapsed_ms=round(elapsed * 1000, 2),
                        attempt=attempt + 1,
                    )
                    
                    # Check if retry needed
                    if self._should_retry(response.status_code, attempt):
                        backoff = self._compute_backoff(attempt)
                        logger.warning(
                            "http_retry",
                            client=self.name,
                            status=response.status_code,
                            attempt=attempt + 1,
                            backoff_seconds=round(backoff, 2),
                        )
                        time.sleep(backoff)
                        attempt += 1
                        continue
                    
                    # Raise for error status codes that shouldn't retry
                    response.raise_for_status()
                    return response
                    
            except httpx.TimeoutException as e:
                last_error = e
                logger.warning(
                    "http_timeout",
                    client=self.name,
                    method=method,
                    url=url,
                    attempt=attempt + 1,
                )
                
                if attempt < self.config.retry.max_attempts - 1:
                    backoff = self._compute_backoff(attempt)
                    time.sleep(backoff)
                    attempt += 1
                    continue
                raise
                
            except httpx.HTTPStatusError as e:
                last_error = e
                if self._should_retry(e.response.status_code, attempt):
                    backoff = self._compute_backoff(attempt)
                    logger.warning(
                        "http_retry",
                        client=self.name,
                        status=e.response.status_code,
                        attempt=attempt + 1,
                        backoff_seconds=round(backoff, 2),
                    )
                    time.sleep(backoff)
                    attempt += 1
                    continue
                raise
                
            except Exception as e:
                last_error = e
                logger.error(
                    "http_error",
                    client=self.name,
                    method=method,
                    url=url,
                    error=str(e),
                    attempt=attempt + 1,
                )
                raise
        
        # Exhausted retries
        if last_error:
            raise last_error
        raise RuntimeError(f"Request failed after {attempt} attempts")
    
    def get(
        self,
        url: str,
        params: Optional[dict[str, Any]] = None,
        **kwargs,
    ) -> httpx.Response:
        """Make GET request."""
        return self.request("GET", url, params=params, **kwargs)
    
    def post(
        self,
        url: str,
        json: Optional[dict[str, Any]] = None,
        **kwargs,
    ) -> httpx.Response:
        """Make POST request."""
        return self.request("POST", url, json=json, **kwargs)
    
    def put(
        self,
        url: str,
        json: Optional[dict[str, Any]] = None,
        **kwargs,
    ) -> httpx.Response:
        """Make PUT request."""
        return self.request("PUT", url, json=json, **kwargs)
    
    def delete(
        self,
        url: str,
        **kwargs,
    ) -> httpx.Response:
        """Make DELETE request."""
        return self.request("DELETE", url, **kwargs)
    
    def close(self) -> None:
        """Close the client."""
        self._client.close()
    
    def __enter__(self):
        return self
    
    def __exit__(self, *args):
        self.close()


# Singleton clients for each API
_clients: dict[str, HttpClient] = {}


def get_http_client(
    name: str,
    config: Optional[HttpClientConfig] = None,
) -> HttpClient:
    """
    Get or create an HTTP client by name.
    
    Args:
        name: Client name
        config: Optional configuration (used only on first creation)
    
    Returns:
        HttpClient instance
    """
    if name not in _clients:
        _clients[name] = HttpClient(config=config, name=name)
    return _clients[name]


def get_gamma_client() -> HttpClient:
    """Get HTTP client for Gamma API."""
    return get_http_client(
        "gamma_api",
        HttpClientConfig(
            base_url="https://gamma-api.polymarket.com",
            rate_limit=RateLimitConfig(
                window_seconds=10,
                max_requests=300,
                burst=50,
                max_concurrency=20,
            ),
        )
    )


def get_data_client() -> HttpClient:
    """Get HTTP client for Data API."""
    return get_http_client(
        "data_api",
        HttpClientConfig(
            base_url="https://data-api.polymarket.com",
            rate_limit=RateLimitConfig(
                window_seconds=10,
                max_requests=200,
                burst=30,
                max_concurrency=15,
            ),
        )
    )


def get_clob_client() -> HttpClient:
    """Get HTTP client for CLOB API."""
    return get_http_client(
        "clob_api",
        HttpClientConfig(
            base_url="https://clob.polymarket.com",
            rate_limit=RateLimitConfig(
                window_seconds=10,
                max_requests=100,
                burst=20,
                max_concurrency=10,
            ),
        )
    )
