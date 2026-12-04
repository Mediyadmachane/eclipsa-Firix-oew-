from alembic import context

from app.db.models import Base
from app.db.session import engine


def include(name, type_, parents):
    """Autogenerate only application tables, excluding PostGIS/Tiger objects."""
    if type_ == "schema":
        return name is None
    if type_ == "table":
        return name in Base.metadata.tables and name not in {
            "spatial_ref_sys",
            "geometry_columns",
            "geography_columns",
        }
    return True


def migrate(conn):
    context.configure(
        connection=conn, target_metadata=Base.metadata, include_name=include
    )
    with context.begin_transaction():
        context.run_migrations()


connection = context.config.attributes.get("connection")
if connection is not None:
    migrate(connection)
else:
    with engine().connect() as conn:
        migrate(conn)
