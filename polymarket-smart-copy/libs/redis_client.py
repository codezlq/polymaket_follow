"""
Redis client for streams and caching.
"""

import json
import os
from typing import Any, Optional, Callable
from dataclasses import dataclass

import redis

from libs.logging import get_logger

logger = get_logger(__name__)


@dataclass
class StreamMessage:
    """Redis stream message."""
    id: str
    data: dict[str, Any]


class RedisClient:
    """
    Redis client wrapper for streams and basic operations.
    """
    
    def __init__(
        self,
        url: Optional[str] = None,
        decode_responses: bool = True,
    ):
        """
        Initialize Redis client.
        
        Args:
            url: Redis URL
            decode_responses: Decode responses to strings
        """
        self.url = url or os.getenv("REDIS_URL", "redis://localhost:6379/0")
        self._client = redis.from_url(
            self.url,
            decode_responses=decode_responses,
        )
        logger.info("redis_client_initialized", url=self._mask_url(self.url))
    
    def _mask_url(self, url: str) -> str:
        """Mask password in URL for logging."""
        if "@" in url:
            parts = url.split("@")
            return f"***@{parts[-1]}"
        return url
    
    @property
    def client(self) -> redis.Redis:
        """Get underlying Redis client."""
        return self._client
    
    def ping(self) -> bool:
        """Check Redis connection."""
        try:
            return self._client.ping()
        except redis.RedisError as e:
            logger.error("redis_ping_failed", error=str(e))
            return False
    
    # ============================================
    # Stream Operations
    # ============================================
    
    def stream_add(
        self,
        stream: str,
        data: dict[str, Any],
        maxlen: int = 10000,
        approximate: bool = True,
    ) -> str:
        """
        Add message to stream.
        
        Args:
            stream: Stream name
            data: Message data
            maxlen: Max stream length
            approximate: Use approximate trimming (faster)
        
        Returns:
            Message ID
        """
        # Serialize nested objects to JSON
        fields = {}
        for k, v in data.items():
            if isinstance(v, (dict, list)):
                fields[k] = json.dumps(v)
            else:
                fields[k] = str(v) if v is not None else ""
        
        msg_id = self._client.xadd(
            stream,
            fields,
            maxlen=maxlen,
            approximate=approximate,
        )
        
        logger.debug(
            "stream_add",
            stream=stream,
            message_id=msg_id,
        )
        
        return msg_id
    
    def stream_read(
        self,
        streams: dict[str, str],
        count: int = 100,
        block: Optional[int] = None,
    ) -> list[tuple[str, list[StreamMessage]]]:
        """
        Read from streams.
        
        Args:
            streams: Dict of stream name to last ID (use '0' for all, '$' for new)
            count: Max messages per stream
            block: Block milliseconds (None for non-blocking)
        
        Returns:
            List of (stream_name, messages) tuples
        """
        result = self._client.xread(
            streams,
            count=count,
            block=block,
        )
        
        if not result:
            return []
        
        parsed = []
        for stream_name, messages in result:
            stream_msgs = []
            for msg_id, fields in messages:
                # Deserialize JSON fields
                data = {}
                for k, v in fields.items():
                    try:
                        data[k] = json.loads(v)
                    except (json.JSONDecodeError, TypeError):
                        data[k] = v
                stream_msgs.append(StreamMessage(id=msg_id, data=data))
            parsed.append((stream_name, stream_msgs))
        
        return parsed
    
    def stream_create_group(
        self,
        stream: str,
        group: str,
        start_id: str = "0",
        mkstream: bool = True,
    ) -> bool:
        """
        Create consumer group.
        
        Args:
            stream: Stream name
            group: Group name
            start_id: Starting message ID
            mkstream: Create stream if not exists
        
        Returns:
            True if created, False if already exists
        """
        try:
            self._client.xgroup_create(
                stream,
                group,
                id=start_id,
                mkstream=mkstream,
            )
            logger.info(
                "stream_group_created",
                stream=stream,
                group=group,
            )
            return True
        except redis.ResponseError as e:
            if "BUSYGROUP" in str(e):
                return False
            raise
    
    def stream_read_group(
        self,
        group: str,
        consumer: str,
        streams: dict[str, str],
        count: int = 100,
        block: Optional[int] = None,
        noack: bool = False,
    ) -> list[tuple[str, list[StreamMessage]]]:
        """
        Read from streams using consumer group.
        
        Args:
            group: Consumer group name
            consumer: Consumer name
            streams: Dict of stream name to ID (use '>' for new messages)
            count: Max messages
            block: Block milliseconds
            noack: Skip pending state
        
        Returns:
            List of (stream_name, messages) tuples
        """
        result = self._client.xreadgroup(
            group,
            consumer,
            streams,
            count=count,
            block=block,
            noack=noack,
        )
        
        if not result:
            return []
        
        parsed = []
        for stream_name, messages in result:
            stream_msgs = []
            for msg_id, fields in messages:
                data = {}
                for k, v in fields.items():
                    try:
                        data[k] = json.loads(v)
                    except (json.JSONDecodeError, TypeError):
                        data[k] = v
                stream_msgs.append(StreamMessage(id=msg_id, data=data))
            parsed.append((stream_name, stream_msgs))
        
        return parsed
    
    def stream_ack(
        self,
        stream: str,
        group: str,
        *message_ids: str,
    ) -> int:
        """
        Acknowledge messages in consumer group.
        
        Args:
            stream: Stream name
            group: Group name
            message_ids: Message IDs to acknowledge
        
        Returns:
            Number of acknowledged messages
        """
        if not message_ids:
            return 0
        return self._client.xack(stream, group, *message_ids)
    
    def stream_len(self, stream: str) -> int:
        """Get stream length."""
        return self._client.xlen(stream)
    
    # ============================================
    # Basic Operations
    # ============================================
    
    def get(self, key: str) -> Optional[str]:
        """Get string value."""
        return self._client.get(key)
    
    def set(
        self,
        key: str,
        value: str,
        ex: Optional[int] = None,
    ) -> bool:
        """Set string value with optional expiry."""
        return self._client.set(key, value, ex=ex)
    
    def delete(self, *keys: str) -> int:
        """Delete keys."""
        if not keys:
            return 0
        return self._client.delete(*keys)
    
    def exists(self, *keys: str) -> int:
        """Check if keys exist."""
        if not keys:
            return 0
        return self._client.exists(*keys)
    
    def incr(self, key: str) -> int:
        """Increment integer value."""
        return self._client.incr(key)
    
    def expire(self, key: str, seconds: int) -> bool:
        """Set key expiry."""
        return self._client.expire(key, seconds)
    
    def close(self) -> None:
        """Close connection."""
        self._client.close()


# Singleton client
_client: Optional[RedisClient] = None


def get_redis_client(url: Optional[str] = None) -> RedisClient:
    """Get or create Redis client singleton."""
    global _client
    if _client is None:
        _client = RedisClient(url=url)
    return _client
