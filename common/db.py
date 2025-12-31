"""
Consolidated database connection management for PdM PoC.

Single source of truth for database connections across all services.
After consolidation, uses single Postgres+TimescaleDB instance.
"""

import logging
from contextlib import contextmanager
from typing import Generator, Optional

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool, QueuePool

from common.config import ServiceConfig

logger = logging.getLogger(__name__)

# Global engine and session factory
_engine: Optional[Engine] = None
_SessionLocal: Optional[sessionmaker] = None


def get_engine(config: Optional[ServiceConfig] = None, pool_size: int = 5, max_overflow: int = 10) -> Engine:
    """
    Get or create the SQLAlchemy engine.

    Args:
        config: Service configuration (uses default if None)
        pool_size: Connection pool size
        max_overflow: Max connections beyond pool_size

    Returns:
        SQLAlchemy Engine instance
    """
    global _engine

    if _engine is not None:
        return _engine

    if config is None:
        config = ServiceConfig()

    database_url = config.database_url

    logger.info(f"Creating database engine: {database_url.split('@')[1]}")  # Log without credentials

    _engine = create_engine(
        database_url,
        poolclass=QueuePool,
        pool_size=pool_size,
        max_overflow=max_overflow,
        pool_pre_ping=True,  # Verify connections before using
        echo=False,  # Set to True for SQL query logging (dev only)
    )

    # Log connection pool events (optional, useful for debugging)
    @event.listens_for(_engine, "connect")
    def receive_connect(dbapi_conn, connection_record):
        logger.debug("Database connection established")

    return _engine


def get_session_factory(config: Optional[ServiceConfig] = None) -> sessionmaker:
    """
    Get or create the session factory.

    Args:
        config: Service configuration (uses default if None)

    Returns:
        SQLAlchemy sessionmaker
    """
    global _SessionLocal

    if _SessionLocal is not None:
        return _SessionLocal

    engine = get_engine(config)
    _SessionLocal = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=engine
    )

    return _SessionLocal


@contextmanager
def get_db_context(config: Optional[ServiceConfig] = None) -> Generator[Session, None, None]:
    """
    Context manager for database sessions with automatic commit/rollback.

    Usage:
        with get_db_context() as session:
            sensor = session.query(Sensor).filter_by(sensor_id="LEAK_01").first()
            session.add(new_alert)
        # Automatic commit on success, rollback on exception

    Args:
        config: Service configuration (uses default if None)

    Yields:
        SQLAlchemy Session
    """
    SessionLocal = get_session_factory(config)
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception as e:
        logger.error(f"Database session error: {e}")
        session.rollback()
        raise
    finally:
        session.close()


def get_db(config: Optional[ServiceConfig] = None) -> Generator[Session, None, None]:
    """
    Dependency injection for FastAPI endpoints.

    Usage:
        @app.get("/sensors")
        def get_sensors(db: Session = Depends(get_db)):
            return db.query(Sensor).all()

    Args:
        config: Service configuration (uses default if None)

    Yields:
        SQLAlchemy Session (no auto-commit)
    """
    SessionLocal = get_session_factory(config)
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def create_tables(engine: Optional[Engine] = None):
    """
    Create all tables defined in common.models.

    WARNING: Only use for testing. Production uses init_db.sql.

    Args:
        engine: SQLAlchemy engine (uses default if None)
    """
    from common.models import Base

    if engine is None:
        engine = get_engine()

    logger.info("Creating database tables...")
    Base.metadata.create_all(bind=engine)
    logger.info("Database tables created successfully")


def drop_tables(engine: Optional[Engine] = None):
    """
    Drop all tables defined in common.models.

    WARNING: Destructive operation. Only use for testing.

    Args:
        engine: SQLAlchemy engine (uses default if None)
    """
    from common.models import Base

    if engine is None:
        engine = get_engine()

    logger.warning("Dropping all database tables...")
    Base.metadata.drop_all(bind=engine)
    logger.info("Database tables dropped")


def reset_connection():
    """
    Reset the global engine and session factory.

    Useful for testing or when switching database URLs.
    """
    global _engine, _SessionLocal

    if _engine is not None:
        _engine.dispose()
        _engine = None

    _SessionLocal = None
    logger.info("Database connection reset")


# ====================================
# BACKWARD COMPATIBILITY
# ====================================

def get_postgres_engine(config: Optional[ServiceConfig] = None) -> Engine:
    """
    DEPRECATED: Use get_engine() instead.

    After DB consolidation, Postgres and TimescaleDB are the same instance.
    """
    logger.warning("get_postgres_engine() is deprecated. Use get_engine() instead.")
    return get_engine(config)


def get_timescale_engine(config: Optional[ServiceConfig] = None) -> Engine:
    """
    DEPRECATED: Use get_engine() instead.

    After DB consolidation, Postgres and TimescaleDB are the same instance.
    """
    logger.warning("get_timescale_engine() is deprecated. Use get_engine() instead.")
    return get_engine(config)
