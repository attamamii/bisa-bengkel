"""Pagination sederhana berbasis query string `limit` dan `offset`."""

from flask import request

from .utils import as_int

DEFAULT_LIMIT = 100
MAX_LIMIT = 500


def paginate(query, default_limit: int = DEFAULT_LIMIT, max_limit: int = MAX_LIMIT):
    """Kembalikan (rows, meta). Aman dipakai untuk data kecil maupun besar."""
    limit = as_int(request.args.get("limit") or default_limit, "limit", minimum=1)
    offset = as_int(request.args.get("offset") or 0, "offset", minimum=0)
    limit = min(limit, max_limit)

    total = query.order_by(None).count()
    rows = query.limit(limit).offset(offset).all()
    return rows, {
        "total": total,
        "limit": limit,
        "offset": offset,
        "has_more": offset + len(rows) < total,
    }
