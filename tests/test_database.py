"""Database infrastructure tests that do not require a live PostgreSQL server."""

from app.db.session import create_database_engine


def test_database_engine_is_lazy() -> None:
    engine = create_database_engine(
        "postgresql+psycopg://evalforge_app:password@localhost:5432/evalforge"
    )

    try:
        assert engine.url.drivername == "postgresql+psycopg"
        assert engine.url.username == "evalforge_app"
        assert engine.pool._pre_ping is True
    finally:
        engine.dispose()


def test_database_session_closes(monkeypatch: object) -> None:
    from app.db import session as session_module

    class TrackingSession:
        closed = False

        def close(self) -> None:
            self.closed = True

    tracking_session = TrackingSession()
    monkeypatch.setattr(session_module, "SessionLocal", lambda: tracking_session)
    session_generator = session_module.get_db_session()

    assert next(session_generator) is tracking_session

    session_generator.close()

    assert tracking_session.closed is True
