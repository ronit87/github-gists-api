"""Small HTTP API that returns a GitHub user's public Gists."""
import json
import logging
import re
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, REGISTRY, generate_latest

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
GITHUB_URL = "https://api.github.com"
USERNAME = re.compile(r"^[A-Za-z0-9-]{1,39}$")

HTTP_REQUESTS = Counter(
    "github_gists_http_requests",
    "Total HTTP requests handled by the GitHub Gists API.",
    ("method", "endpoint", "status"),
)
HTTP_REQUEST_DURATION = Histogram(
    "github_gists_http_request_duration_seconds",
    "HTTP request duration in seconds.",
    ("method", "endpoint"),
)
HTTP_REQUESTS_IN_PROGRESS = Gauge(
    "github_gists_http_requests_in_progress",
    "Current number of HTTP requests being handled.",
)


def get_public_gists(username):
    """Fetch public Gists from GitHub and return the decoded JSON list."""
    request = Request(
        f"{GITHUB_URL}/users/{username}/gists",
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "github-gists-takehome",
        },
    )
    try:
        with urlopen(request, timeout=5) as response:
            gists = json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        if error.code == 404:
            raise ValueError("GitHub user not found") from error
        raise RuntimeError("GitHub API request failed") from error
    except (URLError, TimeoutError, OSError) as error:
        raise RuntimeError("Could not connect to GitHub API") from error
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise RuntimeError("GitHub returned invalid JSON") from error

    if not isinstance(gists, list):
        raise RuntimeError("GitHub returned an unexpected response")
    return gists


class GistsHandler(BaseHTTPRequestHandler):
    def send_json(self, status, data):
        self._response_status = status
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _endpoint_label(self):
        if self.path == "/health":
            return "/health"
        if self.path == "/metrics":
            return "/metrics"
        username = self.path.strip("/")
        if username and "/" not in username and USERNAME.fullmatch(username):
            return "/{username}"
        return "/invalid"

    def do_GET(self):
        endpoint = self._endpoint_label()
        started = time.perf_counter()
        self._response_status = 500
        HTTP_REQUESTS_IN_PROGRESS.inc()
        try:
            self._handle_get()
        finally:
            HTTP_REQUESTS.labels("GET", endpoint, str(self._response_status)).inc()
            HTTP_REQUEST_DURATION.labels("GET", endpoint).observe(time.perf_counter() - started)
            HTTP_REQUESTS_IN_PROGRESS.dec()

    def _handle_get(self):
        if self.path == "/metrics":
            body = generate_latest(REGISTRY)
            self._response_status = 200
            self.send_response(200)
            self.send_header("Content-Type", CONTENT_TYPE_LATEST)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        # The only application route is /<username>.
        username = self.path.strip("/")
        if self.path == "/health":
            self.send_json(200, {"status": "healthy"})
            return
        if not username or "/" in username:
            self.send_json(404, {"error": "Use GET /<username>"})
            return
        if not USERNAME.fullmatch(username):
            self.send_json(400, {"error": "Invalid GitHub username"})
            return

        logging.info("Fetching public Gists for %s", username)
        try:
            self.send_json(200, get_public_gists(username))
        except ValueError as error:
            self.send_json(404, {"error": str(error)})
        except RuntimeError as error:
            logging.warning("%s", error)
            self.send_json(502, {"error": str(error)})

    def log_message(self, format, *args):
        logging.info("%s - %s", self.address_string(), format % args)


if __name__ == "__main__":
    logging.info("Starting server on port 8080")
    ThreadingHTTPServer(("0.0.0.0", 8080), GistsHandler).serve_forever()
