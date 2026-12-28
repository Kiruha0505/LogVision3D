"""Offline owner access. Write the code only to the operator's terminal."""

import argparse

import psycopg
from psycopg.rows import dict_row

from . import access, ingress
from . import storage as db


def issue(username=None):
    if not ingress.LIVE:
        raise SystemExit("Live only")
    with psycopg.connect(db.PG, row_factory=dict_row) as conn:
        conn.execute(access.LOCK)
        if username:
            name = username.lower()
            target = access.account(conn, name)
            if (
                not target
                or target["role"] != "admin"
                or target["blocked"]
                or target["pending"]
            ):
                raise SystemExit("Active administrator required")
            return access.generate(conn, "reset", name, "admin", subject=target)["code"]
        if conn.execute("SELECT 1 FROM accounts LIMIT 1").fetchone():
            raise SystemExit("Already configured")
        return access.generate(conn, "setup", "", "admin")["code"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--reset", metavar="ADMIN")
    print(issue(parser.parse_args().reset))
