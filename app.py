"""Entry point for Vercel.

Vercel looks for an object called `app` in a file such as app.py at the top
of the project. The real application lives in kavach/main.py; this file only
points to it. Locally you can keep using:  uvicorn kavach.main:app --reload
"""
from kavach.main import app  # noqa: F401  (imported so Vercel can find it)
