"""Render entry point; keep the Kaggle worker's app import unchanged."""
from app import app
from render_automation import router

# Register API routes ahead of the catch-all static mount.
static_mount = app.router.routes.pop()
assert getattr(static_mount, "name", None) == "static"
app.include_router(router)
app.router.routes.append(static_mount)
