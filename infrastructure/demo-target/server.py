"""A pretend "payment API" that you can break on purpose, to demo an outage.

    http://localhost:9000/          the endpoint PulseOps monitors (200 or 503)
    http://localhost:9000/control   a page with "Break it" and "Fix it" buttons

Inside docker-compose, PulseOps reaches it at http://demo-target:9000/
"""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

healthy = True

CONTROL_PAGE = """<!doctype html><title>Demo payment API</title>
<body style="font-family: system-ui; margin: 3rem">
<h1>Demo payment API is {state}</h1>
<form method="post" action="/down"><button>Break it (return 503)</button></form>
<br>
<form method="post" action="/up"><button>Fix it (return 200)</button></form>
"""


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/control":
            page = CONTROL_PAGE.format(state="HEALTHY" if healthy else "BROKEN")
            self._send(200, page, "text/html")
        else:
            self._send_status()

    def do_HEAD(self):
        self._send_status()

    def do_POST(self):
        global healthy
        if self.path not in ("/up", "/down"):
            self._send(404, "not found", "text/plain")
            return
        healthy = self.path == "/up"
        self.send_response(303)  # go back to the control page
        self.send_header("Location", "/control")
        self.end_headers()

    def _send_status(self):
        if healthy:
            self._send(200, '{"status": "ok"}', "application/json")
        else:
            self._send(503, '{"status": "unavailable"}', "application/json")

    def _send(self, status, body, content_type):
        data = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)


if __name__ == "__main__":
    print("Demo target listening on port 9000", flush=True)
    ThreadingHTTPServer(("0.0.0.0", 9000), Handler).serve_forever()
