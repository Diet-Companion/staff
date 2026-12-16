"""The only way out of a model container: a CONNECT proxy with a fixed list of hosts (S-SEC-007, S-DEVOPS-023).

Stdlib only, because model_container.py runs it from a plain Python image. It opens a tunnel to port 443 of a host
that is on the list, spelled exactly, and refuses everything else. Names resolve here and never in the model's
container. It prints two counts when it stops and no host name: the log is public, and a name could carry data.

Usage: egress_proxy.py PORT HOST [HOST ...]
"""
import re
import select
import signal
import socket
import socketserver
import sys
import threading

IDLE_SECONDS = 600
MAX_HEAD = 8192
CONNECT = re.compile(rb"^CONNECT ([A-Za-z0-9.-]{1,253}):([0-9]{1,5}) HTTP/1\.[01]\r\n")


def target(head, allowed):
    """The host to connect to, or None when the request isn't allowed."""
    m = CONNECT.match(head)
    if not m or m.group(2) != b"443":
        return None
    host = m.group(1).decode("ascii").lower()
    return host if host in allowed else None


def relay(a, b):
    """Copy both ways. A side that stops sending is closed towards the other, which may still be answering."""
    peer, open_ends = {a: b, b: a}, [a, b]
    while open_ends:
        ready, _, _ = select.select(open_ends, [], [], IDLE_SECONDS)
        if not ready:
            return
        for side in ready:
            data = side.recv(65536)
            if data:
                peer[side].sendall(data)
                continue
            open_ends.remove(side)
            try:
                peer[side].shutdown(socket.SHUT_WR)
            except OSError:
                return


class Handler(socketserver.BaseRequestHandler):
    def handle(self):
        server = self.server
        self.request.settimeout(30)
        head = b""
        try:
            while b"\r\n\r\n" not in head and len(head) < MAX_HEAD:
                part = self.request.recv(4096)
                if not part:
                    return
                head += part
            host = target(head, server.allowed)
            server.count(host is not None)
            if host is None:
                self.request.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                return
            with socket.create_connection((host, 443), timeout=30) as upstream:
                upstream.settimeout(None)
                self.request.settimeout(None)
                self.request.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
                rest = head.split(b"\r\n\r\n", 1)[1]
                if rest:
                    upstream.sendall(rest)
                relay(self.request, upstream)
        except OSError:
            return


class Proxy(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, address, allowed):
        super().__init__(address, Handler)
        self.allowed = frozenset(h.lower() for h in allowed)
        self.counts = {True: 0, False: 0}
        self.lock = threading.Lock()

    def count(self, ok):
        with self.lock:
            self.counts[ok] += 1


def main():
    port, hosts = int(sys.argv[1]), sys.argv[2:]
    proxy = Proxy(("0.0.0.0", port), hosts)

    def stop(*_):
        print(f"egress: {proxy.counts[True]} allowed, {proxy.counts[False]} refused", flush=True)
        sys.exit(0)
    signal.signal(signal.SIGTERM, stop)
    print("ready", flush=True)
    proxy.serve_forever()


if __name__ == "__main__":
    main()
