"""Database connection for dedicated roles on the research storage VM."""
import os
from pathlib import Path

from heist.config import DatabaseSettings


def configuration(path):
    from dotenv import dotenv_values

    path = Path(path)
    if (path.is_symlink() or not path.is_file() or path.stat().st_mode & 0o077
            or path.stat().st_uid != os.geteuid()):
        raise ValueError('Use a private storage worker environment file')
    return dotenv_values(path)


def connect(values):
    import psycopg2

    settings = DatabaseSettings.from_mapping(values, timeout=5)
    ca = Path(values.get('DB_SSL_ROOT_CERT') or '')
    if (settings.user in ('postgres', 'root') or not settings.password
            or not ca.is_absolute() or not ca.is_file()):
        raise ValueError('Configure the restricted database login and an absolute database CA file')
    return psycopg2.connect(
        host=settings.host, port=settings.port, dbname=settings.name, user=settings.user,
        password=settings.password, connect_timeout=settings.connect_timeout,
        sslmode='verify-full', sslrootcert=str(ca),
        options='-c statement_timeout=15000 -c lock_timeout=5000',
    )
