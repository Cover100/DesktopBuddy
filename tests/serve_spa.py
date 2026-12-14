"""Dev helper: serve the built SPA from the mock Buddy server on a port, print the URL, run until killed. python3 tests/serve_spa.py [port]"""
import sys, tempfile, threading, time
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "workout"))
from mock_server import MockBuddyServer, BuddyStore  # noqa: E402

d = tempfile.mkdtemp(prefix="buddy-serve-")
srv = MockBuddyServer(("127.0.0.1", int(sys.argv[1]) if len(sys.argv) > 1 else 0), BuddyStore(Path(d) / "data"),
                      index_html=ROOT / "workout" / "web" / "dist" / "index.html", pin="482913", api_key="k" * 32)
print("http://127.0.0.1:%d" % srv.server_address[1], flush=True)
try:
    srv.serve_forever()
finally:
    import shutil; shutil.rmtree(d, ignore_errors=True)
