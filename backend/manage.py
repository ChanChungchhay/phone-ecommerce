#!/usr/bin/env python
import os
import sys


if __name__ == "__main__":
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "smcs.settings")
    # Local commands (runserver, test, seed_demo) default to debug on. Docker images set DJANGO_DEBUG=0,
    # and staging sets it explicitly, so this default never reaches a served environment.
    os.environ.setdefault("DJANGO_DEBUG", "1")
    os.environ.setdefault("SMCS_ENVIRONMENT", "test" if sys.argv[1:2] == ["test"] else "development")
    from django.core.management import execute_from_command_line

    execute_from_command_line(sys.argv)
