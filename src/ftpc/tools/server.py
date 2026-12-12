"""server: the FTP server FTPC's test talks to, in the container.

    FTP_USER=... FTP_PASS=... python3 server.py [--no-mlsd] [--port N]

It serves /srv to that user (everything allowed) and /srv/pub to anybody
(reading only), on the TAP device's address (or $FTP_BIND). --no-mlsd takes MLSD away, as
old servers have it: the client then has to make do with LIST. --port: not 21.
"""
import os
import sys

from pyftpdlib.authorizers import DummyAuthorizer
from pyftpdlib.handlers import FTPHandler
from pyftpdlib.servers import FTPServer


class Handler(FTPHandler):
    pass


auth = DummyAuthorizer()
auth.add_user(os.environ["FTP_USER"], os.environ["FTP_PASS"], "/srv", perm="elradfmwMT")
auth.add_anonymous("/srv/pub")
Handler.authorizer = auth
Handler.passive_ports = range(50000, 50020)
Handler.banner = "the test's FTP server"
if "--no-mlsd" in sys.argv:
    Handler.proto_cmds = {k: v for k, v in FTPHandler.proto_cmds.items() if k not in ("MLSD", "MLST")}
port = int(sys.argv[sys.argv.index("--port") + 1]) if "--port" in sys.argv else 21
FTPServer((os.environ.get("FTP_BIND", "10.65.0.1"), port), Handler).serve_forever()
