"""API route modules.

``register_routes`` imports each module that exists so the app can be built
incrementally while feature modules land.  Tests import the route modules
directly where needed.
"""

from __future__ import annotations

import importlib

from fastapi import FastAPI

ROUTE_MODULES = (
    "auth",
    "health",
    "ledger",
    "imports",
    "advice",
    "scenarios",
    "privacy",
    "audit",
    "benchmark",
    "market",
    "rag",
    "automation",
    "demo",
)


def register_routes(app: FastAPI) -> list[str]:
    loaded: list[str] = []
    for name in ROUTE_MODULES:
        try:
            module = importlib.import_module(f"pvcfo.api.routes.{name}")
        except ModuleNotFoundError as exc:
            if exc.name == f"pvcfo.api.routes.{name}":
                continue
            raise
        router = getattr(module, "router", None)
        if router is not None:
            app.include_router(router)
            loaded.append(name)
    return loaded
