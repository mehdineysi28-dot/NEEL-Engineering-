"""Gunicorn/WSGI entry point. Requires NEEL environment configuration."""

from .app import build_bridge_from_environment

application = build_bridge_from_environment()
