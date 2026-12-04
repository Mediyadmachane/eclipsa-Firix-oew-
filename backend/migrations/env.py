from alembic import context

from app.db.models import Base
from app.db.session import engine


def include(name, type_, parents):
    return type_ != "table" or name not in {
        "spatial_ref_sys",
        "geometry_columns",
        "geography_columns",
    }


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
