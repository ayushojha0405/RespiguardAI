"""Production WSGI entry point for RespiGuard AI.

Linux (Docker / Gunicorn — keep 1 worker + multiple threads to share GPU VRAM & job registry):
  gunicorn -w 1 --threads 4 --timeout 120 -b 0.0.0.0:5000 wsgi:app

Windows (Waitress):
  python wsgi.py
"""

import os

from app import app  # noqa: E402


if __name__ == "__main__":
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "5000"))
    try:
        from waitress import serve
        print(f"[RespiGuard] Serving via Waitress on http://{host}:{port}")
        serve(app, host=host, port=port, threads=4)
    except ImportError:
        app.run(host=host, port=port, debug=False)
