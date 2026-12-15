"""Fixed TCP ports for tests that must know a port before the server binds it.

"Bind port 0, note the number, close, bind it later" races: the number comes from the kernel's ephemeral range, so the next socket
that asks for any port (the stream server, an outgoing connection) can get it first. That failed a CI run with "Address already in
use". These ports lie below the range, where only somebody asking for that very number gets it."""
import random
import socket

LOW, HIGH = 20000, 30000                       # Linux hands out 32768-60999 by default


def free_port() -> int:
    for port in random.sample(range(LOW, HIGH), 200):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
            except OSError:
                continue
        return port
    raise RuntimeError("no free port for the test")
