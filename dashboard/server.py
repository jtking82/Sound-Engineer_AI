"""The dashboard web server.

Run it on the booth computer with `python -m dashboard`, then open
http://<booth-computer-ip>:8000 on the iPad or any computer on the network.
"""

from __future__ import annotations

import argparse
import logging
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from dashboard.demo import demo_order
from dashboard.settings import load_settings
from dashboard.state import ServiceState
from dashboard.sync import ServiceSync
from planning_center.client import PlanningCenterClient

STATIC_DIR = Path(__file__).parent / "static"
NO_CACHE = {"Cache-Control": "no-store"}


class PositionRequest(BaseModel):
    action: Literal["next", "prev"]


def create_app(state: ServiceState, sync: ServiceSync | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        stop = threading.Event()
        thread = None
        if sync is not None:
            thread = threading.Thread(
                target=sync.run_forever, args=(stop,), name="service-order-sync", daemon=True
            )
            thread.start()
        yield
        stop.set()
        if thread is not None:
            thread.join(timeout=5)

    app = FastAPI(
        title="Sound-Engineer_AI dashboard",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    @app.get("/api/service-order")
    def service_order() -> dict:
        return state.snapshot()

    @app.post("/api/position")
    def position(request: PositionRequest) -> dict:
        moved = state.move(1 if request.action == "next" else -1)
        snapshot = state.snapshot()
        if not moved and snapshot["mode"] == "live":
            raise HTTPException(status_code=409, detail="Following Services LIVE")
        return snapshot

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html", headers=NO_CACHE)

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    return app


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="python -m dashboard", description="Sound-Engineer_AI dashboard"
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="show a made-up plan (no Planning Center token needed)",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    settings = load_settings()
    state = ServiceState()
    sync = None
    if args.demo:
        state.set_order(demo_order())
    else:
        client = (
            PlanningCenterClient(settings.pco_app_id, settings.pco_secret)
            if settings.configured
            else None
        )
        sync = ServiceSync(client, state, settings.cache_path, settings.service_type)

    print(f"Dashboard running — open http://<this-computer's-IP>:{settings.port} on the iPad")
    uvicorn.run(create_app(state, sync), host="0.0.0.0", port=settings.port, log_level="warning")
