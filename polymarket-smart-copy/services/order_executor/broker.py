"""
Redis Stream Broker for Order Executor

Handles stream consumption and production.
"""

from typing import Any, Callable, Optional

from libs.logging import get_logger
from libs.redis_client import get_redis_client, RedisClient, StreamMessage

logger = get_logger(__name__)


class StreamBroker:
    """
    Broker for Redis stream operations.
    
    Handles:
    - Consumer group management
    - Message consumption with acknowledgment
    - Message production
    """
    
    def __init__(
        self,
        redis_client: Optional[RedisClient] = None,
        consumer_group: str = "order_executor",
        consumer_name: str = "executor_1",
    ):
        """
        Initialize broker.
        
        Args:
            redis_client: Redis client
            consumer_group: Consumer group name
            consumer_name: Consumer name within group
        """
        self.redis = redis_client or get_redis_client()
        self.consumer_group = consumer_group
        self.consumer_name = consumer_name
    
    def ensure_group(self, stream: str) -> None:
        """Ensure consumer group exists."""
        self.redis.stream_create_group(
            stream,
            self.consumer_group,
            start_id="$",
            mkstream=True,
        )
    
    def consume(
        self,
        stream: str,
        handler: Callable[[StreamMessage], bool],
        count: int = 10,
        block_ms: int = 1000,
    ) -> int:
        """
        Consume messages from stream.
        
        Args:
            stream: Stream name
            handler: Message handler (returns True if processed successfully)
            count: Max messages to consume
            block_ms: Block timeout in milliseconds
        
        Returns:
            Number of messages processed
        """
        self.ensure_group(stream)
        
        result = self.redis.stream_read_group(
            group=self.consumer_group,
            consumer=self.consumer_name,
            streams={stream: ">"},
            count=count,
            block=block_ms,
        )
        
        processed = 0
        
        for stream_name, messages in result:
            for msg in messages:
                try:
                    success = handler(msg)
                    
                    if success:
                        self.redis.stream_ack(stream_name, self.consumer_group, msg.id)
                        processed += 1
                        
                except Exception as e:
                    logger.error(
                        "message_handler_error",
                        stream=stream_name,
                        message_id=msg.id,
                        error=str(e),
                    )
        
        return processed
    
    def produce(
        self,
        stream: str,
        data: dict[str, Any],
        maxlen: int = 10000,
    ) -> str:
        """
        Produce message to stream.
        
        Args:
            stream: Stream name
            data: Message data
            maxlen: Max stream length
        
        Returns:
            Message ID
        """
        return self.redis.stream_add(stream, data, maxlen=maxlen)
