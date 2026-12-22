"""HTTPS CONNECT relay; browsers never get a direct internet route."""
import ipaddress
import os
import re
import selectors
import socket
import socketserver
import time

HOST = re.compile(r"[a-zA-Z0-9.-]{1,253}")
NEVER = (ipaddress.ip_network("100.64.0.0/10"),)
MAX = 40 * 1024 * 1024

def allowed_ip(s):
    a = ipaddress.IPv4Address(s)
    return (a.is_global and not a.is_multicast and not a.is_reserved
            and not any(a in n for n in NEVER))

class Relay(socketserver.StreamRequestHandler):
    def handle(self):
        self.request.settimeout(8)
        try:
            first = self.rfile.readline(1024).decode("ascii").strip().split()
            if len(first) != 3 or first[0] != "CONNECT" or not first[1].endswith(":443"):
                raise ValueError
            host = first[1][:-4].lower().rstrip(".")
            if not HOST.fullmatch(host) or "." not in host or host.endswith((".local", ".home.arpa", ".test", ".internal", ".localhost")):
                raise ValueError
            for _ in range(64):
                line = self.rfile.readline(8192)
                if line in (b"\r\n", b"\n"):
                    break
                if not line or len(line) >= 8192:
                    raise ValueError
            else:
                raise ValueError
            peers = sorted({x[4][0] for x in socket.getaddrinfo(host, 443, socket.AF_INET, socket.SOCK_STREAM)})
            if not peers or not all(allowed_ip(p) for p in peers):
                raise ValueError
            upstream = None
            for p in peers[:4]:
                try:
                    upstream = socket.create_connection((p, 443), timeout=3)
                    break
                except OSError:
                    continue
            if not upstream:
                raise OSError
        except (OSError, UnicodeError, ValueError):
            self.wfile.write(b"HTTP/1.1 403 Forbidden\r\nConnection: close\r\nContent-Length: 0\r\n\r\n")
            return
        with upstream, selectors.DefaultSelector() as sel:
            self.wfile.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
            self.request.settimeout(8)
            sel.register(upstream, selectors.EVENT_READ, self.request)
            sel.register(self.request, selectors.EVENT_READ, upstream)
            deadline = time.monotonic() + 55
            moved = 0
            try:
                while time.monotonic() < deadline and moved < MAX:
                    for key, _ in sel.select(timeout=1):
                        chunk = key.fileobj.recv(65536)
                        if not chunk:
                            return
                        moved += len(chunk)
                        key.data.sendall(chunk)
            except OSError:
                return

if __name__ == "__main__":
    class Server(socketserver.ThreadingTCPServer):
        daemon_threads = True
        allow_reuse_address = True
    with Server((os.environ.get("SNAPSHOT_BIND","0.0.0.0"), 3128), Relay) as relay:
        relay.serve_forever()
