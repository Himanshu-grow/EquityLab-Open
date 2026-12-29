"""Manual PostgreSQL backup and restore. Requires matching PostgreSQL client tools."""
import argparse
import os
import subprocess
from pathlib import Path

from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import make_url


def connection_env(variable):
    raw = os.environ.get(variable)
    if not raw:
        raise SystemExit(f'Set {variable} in the environment first.')
    url = make_url(raw.replace('postgres://', 'postgresql://', 1))
    if url.get_backend_name() != 'postgresql' or not all((url.host, url.username, url.database)):
        raise SystemExit('A PostgreSQL connection URL is required.')
    env = os.environ.copy()
    env.update(PGHOST=url.host, PGPORT=str(url.port or 5432), PGUSER=url.username,
               PGDATABASE=url.database, PGPASSWORD=url.password or '', PGSSLMODE='verify-full',
               PGSSLROOTCERT='system')
    if 'channel_binding' in url.query:
        env['PGCHANNELBINDING'] = url.query['channel_binding']
    return url, env


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['dump', 'restore'])
    parser.add_argument('--file', required=True)
    parser.add_argument('--confirm-empty-target', action='store_true')
    args = parser.parse_args()
    path = Path(args.file).resolve()
    if args.action == 'dump':
        _, env = connection_env('DATABASE_URL')
        # Exclusive creation prevents overwriting an earlier backup.
        with path.open('xb') as output:
            result = subprocess.run(['pg_dump', '--format=custom', '--no-owner',
                '--exclude-table-data=sessions', '--exclude-table-data=login_attempts'],
                env=env, stdout=output)
        if result.returncode:
            raise SystemExit('Backup failed. The output is incomplete; do not use it.')
        subprocess.run(['pg_restore', '--list', str(path)], check=True, stdout=subprocess.DEVNULL)
        print(f'Backup created and archive listing verified: {path}')
    else:
        if not args.confirm_empty_target:
            raise SystemExit('Restore requires --confirm-empty-target and a fresh database.')
        url, env = connection_env('RESTORE_DATABASE_URL')
        engine = create_engine(url.set(drivername='postgresql+psycopg'),
                               connect_args={'sslmode': 'verify-full', 'sslrootcert': 'system'},
                               hide_parameters=True)
        try:
            if inspect(engine).get_table_names():
                raise SystemExit('Restore target contains tables. Use a fresh empty database.')
        finally:
            engine.dispose()
        subprocess.run(['pg_restore', '--exit-on-error', '--no-owner', '--no-acl',
                        '--dbname', env['PGDATABASE'], str(path)], env=env, check=True)
        print('Restore completed. Point the app at the restored database only after verification.')


if __name__ == '__main__':
    main()
