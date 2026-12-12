"""Loopback preview server that refuses symlinks and never leaves the tree."""

from __future__ import annotations

import http.server
import os
import socketserver

from . import log


def _make_handler(root: str):
    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw):
            super().__init__(*a, directory=root, **kw)

        def log_message(self, *_a):        # quiet; cli-extended owns logging
            return

        def translate_path(self, path):
            resolved = os.path.realpath(super().translate_path(path))
            if not (resolved == root or resolved.startswith(root + os.sep)):
                log.warn("preview refused a path outside the mirror")
                return os.path.join(root, "__forbidden__")
            if os.path.islink(super().translate_path(path)):
                return os.path.join(root, "__forbidden__")
            return resolved

    return Handler


def serve(root: str, port: int = 8080, host: str = "127.0.0.1") -> None:
    root = os.path.realpath(root)
    handler = _make_handler(root)
    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.TCPServer((host, port), handler) as srv:
        log.info("serving %s at http://%s:%d/ (ctrl-c to stop)", root, host, port)
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            log.info("preview stopped")
