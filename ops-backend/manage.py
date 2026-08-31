"""Local development entry point.

Run ``python3 manage.py`` to start the FastAPI service with hot reload enabled.
"""

import os
import socket

import uvicorn


def ensure_port_available(host: str, port: int) -> None:
    """Fail early instead of starting a second development server on the same port."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        try:
            probe.bind((host, port))
        except OSError as exc:
            raise SystemExit(
                f"Port {port} is already in use. Stop the existing backend process before starting manage.py."
            ) from exc


if __name__ == "__main__":
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "9091"))
    ensure_port_available(host, port)
    uvicorn.run(
        "app.main:app",
        host=host,
        port=port,
        reload=os.getenv("RELOAD", "false").lower() in {"1", "true", "yes"},
        access_log=False,
    )
