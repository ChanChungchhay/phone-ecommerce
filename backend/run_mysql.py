"""Run the local store against an existing MySQL schema without saving a password."""

import argparse
from getpass import getpass
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys

import django
from django.core.management import call_command, CommandError
from django.db import connection, DatabaseError
from django.db.migrations.executor import MigrationExecutor


ROOT = Path(__file__).resolve().parents[1]
WEB = "http://localhost:5174"
API = "http://127.0.0.1:8001"


def check_schema(check_only):
    tables = set(connection.introspection.table_names(include_views=True))
    print(f"Connected to MySQL. Found {len(tables)} tables and views.")
    if tables and not {"django_migrations", "commerce_order", "commerce_user"}.issubset(tables):
        raise SystemExit("This schema contains other tables and does not look like this Django project. No changes made.")
    executor = MigrationExecutor(connection)
    executor.loader.check_consistent_history(connection)
    if tables and ("commerce", "0001_initial") not in executor.loader.applied_migrations:
        raise SystemExit("The SMCS migration history is missing. No changes made.")
    plan = executor.migration_plan(executor.loader.graph.leaf_nodes())
    if plan:
        print("Pending migrations")
        for migration, _ in plan:
            print(f"  {migration}")
        if check_only:
            raise SystemExit("Migrations are pending. No changes made.")
        print("Migrations can change existing tables and data. Back up the schema first.")
        if input("Type MIGRATE to apply these migrations, or press Enter to stop. ").strip() != "MIGRATE":
            raise SystemExit("No changes made.")
        call_command("migrate", interactive=False)
        if not tables and input("Type DEMO for sample products and accounts, or press Enter to skip. ").strip() == "DEMO":
            call_command("seed_demo")
    print("MySQL schema is ready.")


def serve():
    frontend = ROOT / "frontend"
    node = shutil.which("node")
    vite = frontend / "node_modules" / "vite" / "bin" / "vite.js"
    if not node or not vite.is_file():
        raise SystemExit("Install Node.js and run npm.cmd --prefix frontend ci first.")
    for host, port in (("127.0.0.1", 8001), ("localhost", 5174)):
        try:
            with socket.create_connection((host, port), timeout=1):
                raise SystemExit(f"Port {port} is busy. Check for an existing MySQL development session.")
        except OSError:
            pass
    env = {k: v for k, v in os.environ.items() if not k.startswith(("DB_", "MYSQL", "DJANGO_"))}
    env["SMCS_API_ORIGIN"] = API
    web = subprocess.Popen([node, str(vite), "--host", "localhost", "--port", "5174", "--strictPort"],
                           cwd=frontend, env=env)
    try:
        print(f"Open {WEB} for the MySQL store. Press Ctrl+C to stop both servers.")
        call_command("runserver", "127.0.0.1:8001", use_reloader=False)
    finally:
        if web.poll() is None:
            web.terminate()
        web.wait()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Only check the connection and migration status.")
    parser.add_argument("--database", default="smcs")
    parser.add_argument("--port", type=int, default=3306)
    args = parser.parse_args()
    print(f"Local development database {args.database} on 127.0.0.1:{args.port}")
    user = os.environ.get("DB_USER") or input("MySQL username (the one you use in Workbench) ").strip()
    if not user:
        raise SystemExit("A MySQL username is required.")
    os.environ.update(
        DJANGO_SETTINGS_MODULE="smcs.settings", DB_ENGINE="mysql", DB_HOST="127.0.0.1",
        DB_PORT=str(args.port), DB_NAME=args.database, DB_USER=user, STOREFRONT_ORIGIN=WEB,
    )
    os.environ.setdefault("DJANGO_DEBUG", "1")
    os.environ.setdefault("SMCS_ENVIRONMENT", "development")
    django.setup()
    if "DB_PASSWORD" not in os.environ:
        if not sys.stdin.isatty():
            raise SystemExit("Open a PowerShell terminal to enter your MySQL password privately.")
        connection.settings_dict["PASSWORD"] = getpass("MySQL password (hidden) ")
    try:
        check_schema(args.check)
    except DatabaseError as exc:
        messages = {1045: "MySQL rejected this login.", 1049: "MySQL could not find this database.",
                    1044: "This account cannot access the database.", 2003: "MySQL is unreachable on this port."}
        raise SystemExit(f"MySQL error {exc.args[0]}. {messages.get(exc.args[0], 'Check your schema and permissions.')}") from None
    finally:
        connection.close()
    if not args.check:
        serve()


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\nStopped.")
    except CommandError as error:
        raise SystemExit(str(error)) from None
