from contextlib import contextmanager
from typing import Generator, List

from sqlalchemy import create_engine, desc
from sqlalchemy.orm import Session, sessionmaker

from services.ai_insight.config import Config
from services.ai_insight.models import AlertInsight, Anomaly, RawReading

# Create engines
postgres_engine = create_engine(Config.POSTGRES_URL)
timescale_engine = create_engine(Config.TIMESCALE_URL)

# Create session factories
PostgresSession = sessionmaker(autocommit=False, autoflush=False, bind=postgres_engine)
TimescaleSession = sessionmaker(autocommit=False, autoflush=False, bind=timescale_engine)


@contextmanager
def get_postgres_context() -> Generator[Session, None, None]:
    session = PostgresSession()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


@contextmanager
def get_timescale_context() -> Generator[Session, None, None]:
    session = TimescaleSession()
    try:
        yield session
        # We usually only read from Timescale here, but commit doesn't hurt
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_recent_readings(session: Session, sensor_id: str, limit: int = 20) -> List[RawReading]:
    """Fetch the last N readings for a sensor from TimescaleDB."""
    return (
        session.query(RawReading)
        .filter(RawReading.sensor_id == sensor_id)
        .order_by(desc(RawReading.timestamp))
        .limit(limit)
        .all()
    )


def get_recent_anomalies(session: Session, sensor_id: str, limit: int = 5) -> List[Anomaly]:
    """Fetch the last N anomalies for a sensor from TimescaleDB."""
    return (
        session.query(Anomaly)
        .filter(Anomaly.sensor_id == sensor_id)
        .order_by(desc(Anomaly.timestamp))
        .limit(limit)
        .all()
    )


def save_insight(session: Session, insight: AlertInsight) -> None:
    """Save the generated insight to Postgres."""
    session.add(insight)
