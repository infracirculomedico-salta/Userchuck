"""
Chatbot Institucional WhatsApp — Círculo Médico de Salta.
Compatibilidad automática con Oracle Linux 8 / RHEL 8 (SQLite 3.26 -> pysqlite3-binary).
"""

import sqlite3
import sys

if sqlite3.sqlite_version_info < (3, 31, 0):
    try:
        import pysqlite3

        sys.modules["sqlite3"] = pysqlite3
        sys.modules["sqlite3.dbapi2"] = pysqlite3.dbapi2
    except ImportError:
        pass
