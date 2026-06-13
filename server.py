#!/usr/bin/env python3
"""
server.py — Local web server for the Transit Dashboard.

Serves dashboard.html at http://localhost:8080 and exposes the data/ CSVs
so the dashboard can auto-load them without needing a manual file upload.

Usage:
    python3 server.py
    python3 server.py --port 9090   # custom port
"""

import http.server
import argparse
import webbrowser
import threading
import time
from pathlib import Path

SCRIPT_DIR = Path(__file__).parent
DATA_DIR   = SCRIPT_DIR / "data"


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(SCRIPT_DIR), **kwargs)

    def do_GET(self):
        if self.path == "/data/orca":
            self._serve_csv(DATA_DIR / "orca_trips.csv")
        elif self.path == "/data/lime":
            self._serve_csv(DATA_DIR / "lime_trips.csv")
        else:
            # Serve dashboard.html at root
            if self.path == "/":
                self.path = "/dashboard.html"
            super().do_GET()

    def _serve_csv(self, path: Path):
        if not path.exists():
            self.send_response(204)   # No content — dashboard shows upload UI
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            return
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "text/csv; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt, *args):
        pass  # Silence request logs for cleaner terminal


def open_browser(port: int):
    time.sleep(0.5)  # Give server a moment to start
    webbrowser.open(f"http://localhost:{port}")


def main():
    parser = argparse.ArgumentParser(description="Transit Dashboard local server")
    parser.add_argument("--port", type=int, default=8080, help="Port to listen on (default: 8080)")
    parser.add_argument("--no-browser", action="store_true", help="Don't auto-open browser")
    args = parser.parse_args()

    server = http.server.HTTPServer(("localhost", args.port), Handler)

    print(f"🚌  Transit Dashboard running at http://localhost:{args.port}")
    print(f"    Data folder: {DATA_DIR}")
    print(f"    Press Ctrl+C to stop\n")

    if not args.no_browser:
        threading.Thread(target=open_browser, args=(args.port,), daemon=True).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n✓  Server stopped.")


if __name__ == "__main__":
    main()
