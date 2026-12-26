import json
import socket
import sys

from assistant import SOCKET
from link import device_status


def call(op, **fields):
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(0.4 if op == "questions" else 65)
            sock.connect(str(SOCKET))
            sock.sendall(
                json.dumps(dict(op=op, **fields), ensure_ascii=False).encode() + b"\n"
            )
            with sock.makefile("rb") as f:
                response = json.loads(f.readline(200000))
                if op == "status":
                    return device_status(response) or response
                return response
    except (FileNotFoundError, ConnectionRefusedError):
        return {"state": "bridge_offline"}
    except TimeoutError:
        return {"state": "timeout"}


if __name__ == "__main__":
    args = sys.argv[1:]
    op = args[0] if args else "status"
    fields = json.loads(args[1]) if len(args) > 1 else {}
    print(json.dumps(call(op, **fields), ensure_ascii=False, indent=2))
