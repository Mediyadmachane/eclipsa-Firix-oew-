from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.config import settings


@lru_cache
def engine():
    return create_engine(
        settings().url,
        pool_pre_ping=True,
        hide_parameters=True,
        connect_args={"connect_timeout": 5, "options": "-c timezone=UTC"},
    )


def session():
    with Session(engine(), expire_on_commit=False) as db:
        yield db
