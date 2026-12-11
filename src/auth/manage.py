"""Manage accounts from the terminal. Examples:
   python -m src.auth.manage create --email nova@example.com --name "Nova Admin" --brand Nova
   python -m src.auth.manage create --email owner@example.com --role platform_admin
   python -m src.auth.manage list
   python -m src.auth.manage set-password --email nova@example.com
   python -m src.auth.manage deactivate --email nova@example.com
"""
import argparse
import getpass
import sys

from src.auth import store


def _ask_password():
    first = getpass.getpass("Password (at least %d characters): " % store.MIN_PASSWORD)
    if first != getpass.getpass("Repeat the password: "):
        sys.exit("The two passwords differ.")
    return first


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m src.auth.manage")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create")
    c.add_argument("--email", required=True)
    c.add_argument("--name", default="")
    c.add_argument("--role", choices=store.ROLES, default="brand_admin")
    c.add_argument("--brand", action="append", default=[], help="repeat for several brands")
    sub.add_parser("list")
    for name in ("set-password", "deactivate", "activate"):
        sub.add_parser(name).add_argument("--email", required=True)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "create":
            store.check_account(a.email, a.role, a.brand)          # fail on a typo before asking for a password
            u = store.create_user(a.email, _ask_password(), a.role, a.brand, a.name)
            print(f"Created {u['email']} ({u['role']}) for: {', '.join(u['brands']) or 'all brands'}")
        elif a.cmd == "list":
            for u in store.list_users():
                print(f"{u['email']:32} {u['role']:15} {'active' if u['active'] else 'DISABLED':9} {', '.join(u['brands']) or 'all brands'}")
        elif a.cmd == "set-password":
            store.set_password(a.email, _ask_password())
            print("Password changed; existing sessions were signed out.")
        else:
            store.set_active(a.email, a.cmd == "activate")
            print(f"{a.email}: {'activated' if a.cmd == 'activate' else 'deactivated and signed out'}")
    except ValueError as e:
        sys.exit(str(e))


if __name__ == "__main__":
    main()
