"""Loopback request guard shared by SpriteMotion's local web servers (standard library only).

A request is local when its Host header is 127.0.0.1:<port> or localhost:<port> (blocks DNS rebinding) and its
Origin header, when present, names the same host. A state-changing request can also be required to carry an Origin.
"""
from __future__ import annotations

from functools import wraps

UNREAD_LIMIT = 1 << 20


class _Counted:
    """A request stream that remembers how much of the body is still unread."""

    def __init__(self, stream, left: int):
        self.stream, self.left = stream, left

    def read(self, size: int = -1) -> bytes:
        data = self.stream.read(self.left if size < 0 else size)
        self.left -= len(data)
        return data

    def __getattr__(self, name):
        return getattr(self.stream, name)


def reads_body(do_post):
    """Decorator for ``do_POST``: whatever body the handler left unread is read before the connection closes.

    Without it a refusal (wrong origin, wrong type) can reach the browser as a dropped connection: Windows resets a
    socket that is closed with unread data. Bodies over 1 MiB are not waited for.
    """
    @wraps(do_post)
    def wrapped(self):
        try:
            length = max(0, int(self.headers.get('Content-Length', '0')))
        except ValueError:
            length = 0
        stream, self.rfile = self.rfile, _Counted(self.rfile, length)
        try:
            do_post(self)
        finally:
            left, self.rfile = self.rfile.left, stream
            if 0 < left <= UNREAD_LIMIT:
                try:
                    stream.read(left)
                except OSError:
                    pass
    return wrapped


def allowed_hosts(port: int) -> set[str]:
    return {f'127.0.0.1:{port}', f'localhost:{port}'}


def is_local(headers, port: int, require_origin: bool = False) -> bool:
    hosts = allowed_hosts(port)
    if headers.get('Host') not in hosts:
        return False
    origin = headers.get('Origin')
    if not origin:
        return not require_origin
    return origin in {'http://' + h for h in hosts}
