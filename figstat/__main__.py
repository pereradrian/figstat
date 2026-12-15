"""python -m figstat [desktop] | serve | user | feedback | demo-file"""
import argparse
import os
import secrets
import sys

from .auth import Store

DEFAULT_DATA = os.environ.get("FIGSTAT_DATA") or os.path.join(os.getcwd(), "data")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="figstat")
    ap.add_argument("--data", default=DEFAULT_DATA, help="data directory of the shared server (default: ./data or $FIGSTAT_DATA)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    dk = sub.add_parser("desktop", help="use FigStat on this computer only: no accounts, no network (the default)")
    dk.add_argument("--port", type=int, default=8781)
    dk.add_argument("--no-browser", action="store_true")
    dk.add_argument("--folder", help="where projects are kept (default: your user profile)")
    s = sub.add_parser("serve", help="run a shared server with accounts")
    s.add_argument("--host", default=os.environ.get("FIGSTAT_HOST", "127.0.0.1"))
    s.add_argument("--port", type=int, default=int(os.environ.get("FIGSTAT_PORT", "8780")))
    us = sub.add_parser("user", help="accounts of the shared server").add_subparsers(dest="action", required=True)
    a = us.add_parser("add", help="create an account and print its first password")
    a.add_argument("email")
    a.add_argument("--name", default="", help="optional display name")
    a.add_argument("--no-password", action="store_true", help="only Google, Microsoft or an e-mailed link")
    us.add_parser("list")
    for act, h in [("password", "set a new random password and print it"), ("disable", "block sign-in (projects are kept)"),
                   ("enable", "allow sign-in again"), ("delete", "remove the account (its project files are kept)")]:
        us.add_parser(act, help=h).add_argument("email")
    sub.add_parser("feedback", help="list the change requests sent from the shared server")
    d = sub.add_parser("demo-file", help="write a demo .pzfx file")
    d.add_argument("path")
    argv = sys.argv[1:] if argv is None else argv
    args = ap.parse_args(argv or ["desktop"])

    if args.cmd == "desktop":
        from . import desktop
        desktop.run(args.folder, args.port, not args.no_browser)
    elif args.cmd == "serve":
        from .server import serve
        serve(args.data, args.host, args.port)
    elif args.cmd == "feedback":
        from .spaces import Collaboration
        items = Collaboration(args.data).feedback()
        for item in items:
            print(f"{item['at']}  {item['from']}  [{item['context']}]\n  {item['text']}\n")
        print(f"{len(items)} message(s)")
    elif args.cmd == "demo-file":
        from . import demo, pzfx
        pzfx.save(demo.build(), args.path)
        print("written", args.path)
    else:
        user_command(Store(args.data), args)
    return 0


def user_command(st, args):
    try:
        if args.action == "add":
            password = None if args.no_password else secrets.token_urlsafe(12)
            st.add(args.email, password, args.name)
            print(f"Account {args.email.strip().lower()} created." + (f" First password: {password}  (change it under Account)" if password else ""))
        elif args.action == "list":
            rows = st.list()
            print(f"{'E-MAIL':36} {'STATUS':9} {'PASSWORD':9} {'LAST LOGIN':20} METHOD")
            for r in rows:
                print(f"{r['email']:36} {r['status']:9} {'yes' if r['password'] else 'no':9} {(r['last_login'] or '-'):20} {r['last_method'] or '-'}")
            print(f"{len(rows)} account(s)")
        elif args.action == "password":
            password = secrets.token_urlsafe(12)
            st.set_password(args.email, password)
            print(f"New password for {args.email}: {password}")
        elif args.action in ("disable", "enable"):
            st.set_enabled(args.email, args.action == "enable")
            print(args.action + "d", args.email)
        elif args.action == "delete":
            st.delete(args.email)
            print("deleted", args.email, "(their project files were kept under", os.path.join(st.dir, "users") + ")")
    except KeyError:
        sys.exit(f"no account for {args.email!r}")
    except (ValueError, OSError) as ex:
        sys.exit(f"error: {ex}")


if __name__ == "__main__":
    sys.exit(main())
