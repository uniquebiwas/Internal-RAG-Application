"""Custom SQLAlchemy types including dialect-adaptive Vector type."""

import json
from typing import Any, Optional
from sqlalchemy import types

try:
    from pgvector.sqlalchemy import Vector as PGVector
except ImportError:
    PGVector = None


class VectorType(types.TypeDecorator):
    """Dialect-aware vector column.

    Uses native PostgreSQL pgvector Vector(dim) when on Postgres,
    and falls back to JSON-serialized string on other dialects (e.g. SQLite for tests).
    """

    impl = types.Text
    cache_ok = True

    def __init__(self, dim: int = 384, *args: Any, **kwargs: Any):
        super().__init__(*args, **kwargs)
        self.dim = dim

    def load_dialect_impl(self, dialect: Any) -> Any:
        if dialect.name == "postgresql" and PGVector is not None:
            return dialect.type_descriptor(PGVector(self.dim))
        return dialect.type_descriptor(types.Text())

    def process_bind_param(self, value: Any, dialect: Any) -> Any:
        if value is None:
            return None
        if dialect.name == "postgresql" and PGVector is not None:
            return value
        if isinstance(value, (list, tuple)):
            return json.dumps([float(x) for x in value])
        return str(value)

    def process_result_value(self, value: Any, dialect: Any) -> Any:
        if value is None:
            return None
        if dialect.name == "postgresql" and PGVector is not None:
            return value
        if isinstance(value, str):
            try:
                return json.loads(value)
            except Exception:
                return value
        return value
