"""Alembic migration environment."""

from logging.config import fileConfig

from sqlalchemy import engine_from_config, pool

from alembic import context
from app.core.config import get_settings
from app.db.models import ALL_MODELS

APP_SCHEMA = "evalforge"
OWNER_ROLE = "evalforge_owner"

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

settings = get_settings()
config.set_main_option(
    "sqlalchemy.url",
    settings.migration_database_url.replace("%", "%%"),
)
target_metadata = ALL_MODELS[0].metadata


def configure_context(**kwargs: object) -> None:
    """Apply migration options shared by online and offline modes."""
    context.configure(
        target_metadata=target_metadata,
        version_table_schema=APP_SCHEMA,
        include_schemas=True,
        compare_type=True,
        compare_server_default=True,
        **kwargs,
    )


def run_migrations_offline() -> None:
    """Generate migration SQL without opening a database connection."""
    configure_context(
        url=config.get_main_option("sqlalchemy.url"),
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.execute(f"SET LOCAL ROLE {OWNER_ROLE}")
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations using the dedicated migration login."""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        configure_context(connection=connection)

        with context.begin_transaction():
            connection.exec_driver_sql(f"SET LOCAL ROLE {OWNER_ROLE}")
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
