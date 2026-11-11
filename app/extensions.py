"""Ekstensi Flask yang dipakai bersama antar modul."""

import sqlite3

from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import event
from sqlalchemy.engine import Engine

db = SQLAlchemy()


@event.listens_for(Engine, "connect")
def _sqlite_pragmas(dbapi_connection, connection_record):
    """Aktifkan WAL + busy timeout agar SQLite tidak mudah 'database is locked'.

    WAL memungkinkan pembaca dan penulis berjalan bersamaan. busy_timeout
    membuat penulis menunggu sebentar (bukan langsung gagal) saat ada transaksi
    lain. Keduanya penting untuk demo dengan beberapa peran sekaligus.
    """
    if not isinstance(dbapi_connection, sqlite3.Connection):
        return
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.execute("PRAGMA foreign_keys=ON")
    finally:
        cursor.close()
