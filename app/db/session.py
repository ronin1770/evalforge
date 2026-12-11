"""SQLAlchemy engine and session management."""

from collections.abc import AsyncGenerator, Generator

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.db import tenant_context  # noqa: F401


def create_database_engine(database_url: str) -> Engine:
    """Create an engine without opening a database connection."""
    return create_engine(
        database_url,
        pool_pre_ping=True,
    )


engine = create_database_engine(get_settings().database_url)
SessionLocal = sessionmaker(
    bind=engine,
    class_=Session,
    autoflush=False,
    expire_on_commit=False,
)


def get_db_session() -> Generator[Session, None, None]:
    """Yield a request-scoped database session and always close it."""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


async def get_async_db_session() -> AsyncGenerator[Session, None]:
    """Yield a session without relying on framework-managed worker threads."""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
