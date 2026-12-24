"""Every log line says when, how serious, which process and which part of the app, so a failure
can be traced from the container's log alone. Personal data never goes in a log."""

import logging
import os
import sys


def role() -> str:
    """Which of the image's processes this is: web, run_scheduler, run_jobs, run_collector…"""
    if os.environ.get("LOG_ROLE"):
        return os.environ["LOG_ROLE"]
    if "gunicorn" in os.path.basename(sys.argv[0]) or "gunicorn" in sys.argv[0]:
        return "web"
    if len(sys.argv) > 1 and os.path.basename(sys.argv[0]) == "manage.py":
        return sys.argv[1]
    return os.path.basename(sys.argv[0]) or "python"


class Role(logging.Filter):
    def filter(self, record):
        record.role = ROLE
        return True


ROLE = role()
