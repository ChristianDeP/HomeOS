"""Vercel Function entry point.

Vercel turns ``api/index.py`` into a Python function and looks for an ASGI
callable named ``app``. vercel.json rewrites every ``/api/*`` request here; the
FastAPI app sees the original path (``/api/v1/...``, ``/api/health``,
``/api/cron/tick``) and routes it itself.

The application code lives in ``backend/app`` (shared with the Docker setup), so
that directory is put on the import path rather than duplicated.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from app.main import app

__all__ = ["app"]
