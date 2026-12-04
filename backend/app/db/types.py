from __future__ import annotations

import json
from typing import Any

from geoalchemy2 import Geometry as GeoAlchemyGeometry
from geoalchemy2.shape import from_shape, to_shape
from shapely import wkt as shapely_wkt
from shapely.geometry.base import BaseGeometry
from sqlalchemy import JSON, Text, TypeDecorator
from sqlalchemy.dialects.postgresql import JSONB as PG_JSONB


class PortableJSONB(TypeDecorator):
    """Uses native PostgreSQL JSONB in production and JSON text in SQLite tests."""

    impl = JSON
    cache_ok = True

    def load_dialect_impl(self, dialect: Any) -> Any:
        if dialect is not None and dialect.name == "postgresql":
            return dialect.type_descriptor(PG_JSONB())
        return dialect.type_descriptor(JSON()) if dialect is not None else JSON()

    def process_bind_param(self, value: Any, dialect: Any) -> Any:
        return value

    def process_result_value(self, value: Any, dialect: Any) -> Any:
        if isinstance(value, str):
            return json.loads(value)
        return value


class PortableGeometry(TypeDecorator):
    """Uses native PostGIS Geometry(SRID 4326) on PostgreSQL and WKT text on SQLite.

    Values in Python can be Shapely geometries, WKT strings, or GeoAlchemy2 WKBElements.
    """

    impl = Text
    cache_ok = True

    def __init__(
        self, geometry_type: str = "GEOMETRY", srid: int = 4326, spatial_index: bool = True
    ):
        super().__init__()
        self.geometry_type = geometry_type
        self.srid = srid
        self.spatial_index = spatial_index

    def load_dialect_impl(self, dialect: Any) -> Any:
        if dialect is not None and dialect.name == "postgresql":
            return dialect.type_descriptor(
                GeoAlchemyGeometry(
                    geometry_type=self.geometry_type,
                    srid=self.srid,
                    spatial_index=self.spatial_index,
                )
            )
        return dialect.type_descriptor(Text()) if dialect is not None else Text()

    def process_bind_param(self, value: Any, dialect: Any) -> Any:
        if value is None:
            return None
        if dialect.name == "postgresql":
            if isinstance(value, BaseGeometry):
                return from_shape(value, srid=self.srid)
            if isinstance(value, str):
                geom = shapely_wkt.loads(value)
                return from_shape(geom, srid=self.srid)
            return value
        # SQLite stores WKT
        if isinstance(value, BaseGeometry):
            return value.wkt
        if isinstance(value, str):
            return value
        return to_shape(value).wkt

    def process_result_value(self, value: Any, dialect: Any) -> BaseGeometry | None:
        if value is None:
            return None
        if isinstance(value, BaseGeometry):
            return value
        if isinstance(value, str):
            return shapely_wkt.loads(value)
        return to_shape(value)
