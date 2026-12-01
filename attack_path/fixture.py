import json
import os
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .lab import HOSTS, HostId, ProfileUnavailable

PORT = 8090


def read_profile(host: HostId) -> str:
    connection = HTTPConnection(host.value, PORT, timeout=1.5)
    expected_profile = HOSTS[host].profile
    expected = json.dumps({"id": host.value, "profile": expected_profile}).encode()
    try:
        connection.request("GET", "/profile")
        response = connection.getresponse()
        if response.status != 200 or response.read(len(expected) + 1) != expected:
            raise ProfileUnavailable
        return expected_profile
    except (OSError, HTTPException) as exc:
        raise ProfileUnavailable from exc
    finally:
        connection.close()


class FixtureHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        host = HOSTS[self.server.host_id]
        if self.path == "/healthz":
            self.reply(200, {"status": "ok"})
        elif self.path == "/profile":
            self.reply(200, {"id": host.id, "profile": host.profile})
        else:
            self.reply(404, {"detail": "Route not found"})

    def reply(self, status: int, payload: dict[str, str]) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class FixtureServer(ThreadingHTTPServer):
    def __init__(self, address: tuple[str, int], host_id: HostId) -> None:
        self.host_id = host_id
        super().__init__(address, FixtureHandler)


if __name__ == "__main__":
    with FixtureServer(("0.0.0.0", PORT), HostId(os.environ["FIXTURE_HOST"])) as server:
        server.serve_forever()
