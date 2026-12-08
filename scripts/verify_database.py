"""Verify runtime connectivity and least-privilege database access."""

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.config import get_settings
from app.db.session import create_database_engine

INSUFFICIENT_PRIVILEGE_SQLSTATE = "42501"


def main() -> None:
    """Check the runtime login and prove that persistent DDL is denied."""
    settings = get_settings()
    runtime_engine = create_database_engine(settings.database_url)

    try:
        with runtime_engine.connect() as connection:
            identity = connection.execute(
                text("SELECT current_user, current_database()")
            ).one()
            schema_access = connection.execute(
                text(
                    "SELECT "
                    "has_schema_privilege(current_user, 'evalforge', 'USAGE'), "
                    "has_schema_privilege(current_user, 'evalforge', 'CREATE')"
                )
            ).one()

        if identity.current_user != "evalforge_app":
            raise RuntimeError(
                f"Expected evalforge_app, connected as {identity.current_user}."
            )
        if not schema_access[0] or schema_access[1]:
            raise RuntimeError("Runtime schema privileges are not least-privilege.")

        try:
            with runtime_engine.begin() as connection:
                connection.execute(
                    text(
                        "CREATE TABLE evalforge.__runtime_ddl_probe "
                        "(id integer PRIMARY KEY)"
                    )
                )
                connection.execute(text("DROP TABLE evalforge.__runtime_ddl_probe"))
        except DBAPIError as exc:
            sqlstate = getattr(exc.orig, "sqlstate", None)
            if sqlstate != INSUFFICIENT_PRIVILEGE_SQLSTATE:
                raise
        else:
            raise RuntimeError("evalforge_app unexpectedly has table DDL permission.")

        print(
            f"Database verification passed for {identity.current_user} "
            f"on {identity.current_database}."
        )
    finally:
        runtime_engine.dispose()


if __name__ == "__main__":
    main()
