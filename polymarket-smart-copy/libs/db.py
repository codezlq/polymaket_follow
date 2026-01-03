"""
Database connection and session management using SQLAlchemy.
"""

import os
from contextlib import contextmanager
from typing import Generator, Optional

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import QueuePool

from libs.logging import get_logger

logger = get_logger(__name__)

# Global engine and session factory
_engine: Optional[Engine] = None
_session_factory: Optional[sessionmaker] = None


def get_database_url() -> str:
    """Get database URL from environment or config."""
    url = os.getenv("DATABASE_URL")
    if not url:
        # Build from components
        user = os.getenv("POSTGRES_USER", "polymarket")
        password = os.getenv("POSTGRES_PASSWORD", "polymarket123")
        host = os.getenv("POSTGRES_HOST", "localhost")
        port = os.getenv("POSTGRES_PORT", "5432")
        db = os.getenv("POSTGRES_DB", "polymarket_copy")
        url = f"postgresql+psycopg://{user}:{password}@{host}:{port}/{db}"
    return url


def get_engine(
    url: Optional[str] = None,
    pool_size: int = 10,
    max_overflow: int = 20,
    echo: bool = False,
) -> Engine:
    """
    Get or create SQLAlchemy engine.
    
    Args:
        url: Database URL. If None, uses environment variables.
        pool_size: Connection pool size.
        max_overflow: Max overflow connections.
        echo: Echo SQL statements.
    
    Returns:
        SQLAlchemy Engine instance.
    """
    global _engine
    
    if _engine is not None:
        return _engine
    
    db_url = url or get_database_url()
    
    _engine = create_engine(
        db_url,
        poolclass=QueuePool,
        pool_size=pool_size,
        max_overflow=max_overflow,
        pool_pre_ping=True,
        pool_recycle=3600,
        echo=echo,
    )
    
    # Log connection events
    @event.listens_for(_engine, "connect")
    def on_connect(dbapi_conn, connection_record):
        logger.debug("database_connection_opened")
    
    @event.listens_for(_engine, "checkout")
    def on_checkout(dbapi_conn, connection_record, connection_proxy):
        logger.debug("database_connection_checkout")
    
    logger.info("database_engine_created", pool_size=pool_size, max_overflow=max_overflow)
    
    return _engine


def get_session_factory(engine: Optional[Engine] = None) -> sessionmaker:
    """Get or create session factory."""
    global _session_factory
    
    if _session_factory is not None:
        return _session_factory
    
    eng = engine or get_engine()
    _session_factory = sessionmaker(
        bind=eng,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )
    
    return _session_factory


@contextmanager
def get_session() -> Generator[Session, None, None]:
    """
    Context manager for database session.
    
    Usage:
        with get_session() as session:
            session.execute(...)
            session.commit()
    """
    factory = get_session_factory()
    session = factory()
    
    try:
        yield session
    except Exception as e:
        session.rollback()
        logger.error("database_session_error", error=str(e))
        raise
    finally:
        session.close()


def async_session_factory():
    """
    Placeholder for async session factory.
    Can be extended to use SQLAlchemy async engine if needed.
    """
    raise NotImplementedError("Async sessions not yet implemented. Use sync sessions.")


def execute_sql(sql: str, params: Optional[dict] = None) -> list:
    """
    Execute raw SQL and return results.
    
    Args:
        sql: SQL string
        params: Parameters dict
    
    Returns:
        List of result rows
    """
    with get_session() as session:
        result = session.execute(text(sql), params or {})
        return result.fetchall()


def check_connection() -> bool:
    """Check if database connection is healthy."""
    try:
        with get_session() as session:
            session.execute(text("SELECT 1"))
        return True
    except Exception as e:
        logger.error("database_connection_check_failed", error=str(e))
        return False
