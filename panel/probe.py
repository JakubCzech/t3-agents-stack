"""HTTP readiness check executed inside the selected container after an update."""

import http.client
import os
import sys

if sys.argv[1] == "reviewer":
    client = http.client.HTTPConnection(os.environ["REVIEWER_IP"], 8765, timeout=3)
    client.request("GET", "/", headers={"Host": os.environ["DASHBOARD_PUBLIC"]})
    expected = 403  # The root is key-protected.
else:
    client = http.client.HTTPConnection("127.0.0.1", 3773, timeout=3)
    client.request("GET", "/")
    expected = 200
sys.exit(client.getresponse().status != expected)
