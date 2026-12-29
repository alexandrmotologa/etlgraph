"""Vercel Python ASGI entrypoint exporting the FastAPI application."""

from etlgraph.server import app

__all__ = ["app"]
