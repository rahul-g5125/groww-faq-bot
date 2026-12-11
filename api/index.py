"""Vercel ASGI entry point using the published, bundled evidence snapshot."""
import os

os.environ["EVIDENCE_MODE"] = "bundle"

from app.api.main import app
