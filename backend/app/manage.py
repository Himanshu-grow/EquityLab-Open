import argparse
import getpass


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('command', choices=['hash-password', 'migrate', 'copy-sqlite'])
    parser.add_argument('--source', help='Path to the original SQLite database')
    parser.add_argument('--apply', action='store_true', help='Write to the configured target database')
    args = parser.parse_args()
    if args.command == 'hash-password':
        from argon2 import PasswordHasher
        password = getpass.getpass('New password (at least 12 characters)  ')
        if len(password) < 12 or password != getpass.getpass('Confirm password  '):
            raise SystemExit('Passwords must match and contain at least 12 characters.')
        print(PasswordHasher().hash(password))
    elif args.command == 'migrate':
        from .database import initialize
        initialize()
        print('Database is up to date.')
    else:
        if not args.source:
            parser.error('--source is required')
        from .transfer import copy_sqlite
        copy_sqlite(args.source, args.apply)


if __name__ == '__main__':
    main()
