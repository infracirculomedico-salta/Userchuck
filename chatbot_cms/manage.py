#!/usr/bin/env python
"""Django's command-line utility for administrative tasks — Chatbot CMS."""
import os
import subprocess
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

# Auto-activar .venv local si existe
venv_win = BASE_DIR / ".venv" / "Scripts" / "python.exe"
venv_unix = BASE_DIR / ".venv" / "bin" / "python"
venv_target = venv_win if venv_win.exists() else (venv_unix if venv_unix.exists() else None)

if venv_target and Path(sys.executable).resolve() != venv_target.resolve():
    sys.exit(subprocess.call([str(venv_target), str(BASE_DIR / "manage.py"), *sys.argv[1:]]))


def main():
    # Compatibilidad automática con Oracle Linux 8 / RHEL 8 (SQLite 3.26 -> pysqlite3-binary)
    import sqlite3
    if sqlite3.sqlite_version_info < (3, 31, 0):
        try:
            import pysqlite3
            sys.modules["sqlite3"] = pysqlite3
            sys.modules["sqlite3.dbapi2"] = pysqlite3.dbapi2
        except ImportError:
            pass

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "chatbot_cms.settings")
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "No se pudo importar Django. Ejecute 'pip install -r requirements.txt' "
            "dentro del entorno virtual .venv."
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
