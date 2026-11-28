"""Gunicorn/WSGI entry point for the integrated NEEL application."""
from .app import build_application_from_environment

application = build_application_from_environment()
