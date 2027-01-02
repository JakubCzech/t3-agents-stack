"""HTTP readiness check executed inside the selected container after an update."""

import http.client
import sys

client = http.client.HTTPConnection("127.0.0.1", 3773, timeout=3)
client.request("GET", "/")
sys.exit(client.getresponse().status != 200)
