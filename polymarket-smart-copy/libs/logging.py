"""
Structured logging setup with trace_id support using structlog
"""

import logging
import sys
import uuid
from contextvars import ContextVar
from typing import Any, Optional

import structlog
from structlog.types import Processor

# Context variable for trace_id
trace_id_var: ContextVar[str] = ContextVar("trace_id", default="")


def get_trace_id() -> str:
    """Get current trace_id or generate a new one."""
    tid = trace_id_var.get()
    if not tid:
        tid = str(uuid.uuid4())[:8]
        trace_id_var.set(tid)
    return tid


def set_trace_id(trace_id: str) -> None:
    """Set trace_id for current context."""
    trace_id_var.set(trace_id)


def new_trace_id() -> str:
    """Generate and set a new trace_id."""
    tid = str(uuid.uuid4())[:8]
    trace_id_var.set(tid)
    return tid


def add_trace_id(
    logger: logging.Logger, method_name: str, event_dict: dict[str, Any]
) -> dict[str, Any]:
    """Processor to add trace_id to log events."""
    event_dict["trace_id"] = get_trace_id()
    return event_dict


def setup_logging(
    level: str = "INFO",
    log_format: str = "json",
    service_name: Optional[str] = None,
) -> None:
    """
    Configure structured logging.
    
    Args:
        level: Log level (DEBUG, INFO, WARNING, ERROR)
        log_format: Output format ('json' or 'console')
        service_name: Service name to include in logs
    """
    # Shared processors
    shared_processors: list[Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso"),
        add_trace_id,
        structlog.processors.StackInfoRenderer(),
        structlog.processors.UnicodeDecoder(),
    ]
    
    if service_name:
        def add_service_name(
            logger: logging.Logger, method_name: str, event_dict: dict[str, Any]
        ) -> dict[str, Any]:
            event_dict["service"] = service_name
            return event_dict
        shared_processors.insert(0, add_service_name)
    
    if log_format == "json":
        # JSON format for production
        renderer = structlog.processors.JSONRenderer()
    else:
        # Console format for development
        renderer = structlog.dev.ConsoleRenderer(colors=True)
    
    # Configure structlog
    structlog.configure(
        processors=shared_processors + [
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        wrapper_class=structlog.stdlib.BoundLogger,
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )
    
    # Configure standard library logging
    formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=shared_processors,
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            renderer,
        ],
    )
    
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)
    
    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.addHandler(handler)
    root_logger.setLevel(getattr(logging, level.upper()))
    
    # Reduce noise from third-party libraries
    for lib in ["httpx", "httpcore", "urllib3", "asyncio"]:
        logging.getLogger(lib).setLevel(logging.WARNING)


def get_logger(name: Optional[str] = None) -> structlog.stdlib.BoundLogger:
    """Get a structured logger instance."""
    return structlog.get_logger(name)


class LogContext:
    """Context manager for adding temporary log context."""
    
    def __init__(self, **kwargs: Any):
        self.kwargs = kwargs
        self._token = None
    
    def __enter__(self):
        structlog.contextvars.bind_contextvars(**self.kwargs)
        return self
    
    def __exit__(self, *args):
        structlog.contextvars.unbind_contextvars(*self.kwargs.keys())
