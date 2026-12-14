from django.db import DEFAULT_DB_ALIAS, connections
from django.db.migrations.executor import MigrationExecutor
from django.http import JsonResponse


def health(request):
    """Liveness for Nginx and Compose: the process answers and the database accepts a query."""
    with connections[DEFAULT_DB_ALIAS].cursor() as cursor:
        cursor.execute("SELECT 1")
    return JsonResponse({"status": "ok"})


def ready(request):
    """Readiness for deploys: the database answers and every migration is applied."""
    checks = {"database": False, "migrations": False}
    try:
        connection = connections[DEFAULT_DB_ALIAS]
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        checks["database"] = True
        executor = MigrationExecutor(connection)
        checks["migrations"] = not executor.migration_plan(executor.loader.graph.leaf_nodes())
    except Exception:  # Report not ready instead of a 500; the cause is in the database logs.
        pass
    ready_now = all(checks.values())
    return JsonResponse({"status": "ready" if ready_now else "not_ready", "checks": checks}, status=200 if ready_now else 503)
