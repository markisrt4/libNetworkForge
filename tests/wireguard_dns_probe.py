"""Minimal DNS test fixture for isolated WireGuard namespaces."""

import socket
import socketserver
import struct
import sys
from threading import Thread

QUERY = bytes.fromhex("123401000001000000000000") + b"\x05forge\x04test\x00\x00\x01\x00\x01"
ANSWER = (
    bytes.fromhex("123481800001000100000000")
    + QUERY[12:]
    + bytes.fromhex("c00c000100010000003c0004cb00712a")
)


class UdpHandler(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        data, sock = self.request
        if data == QUERY:
            sock.sendto(ANSWER, self.client_address)


class TcpHandler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        self.connection.settimeout(2)
        length = self.rfile.read(2)
        if len(length) == 2 and self.rfile.read(struct.unpack("!H", length)[0]) == QUERY:
            self.wfile.write(struct.pack("!H", len(ANSWER)) + ANSWER)


def serve(address: str, interface: str) -> None:
    with (
        socketserver.UDPServer((address, 53), UdpHandler) as udp,
        socketserver.TCPServer((address, 53), TcpHandler) as tcp,
    ):
        for server in (udp, tcp):
            server.socket.setsockopt(
                socket.SOL_SOCKET, socket.SO_BINDTODEVICE, interface.encode() + b"\x00"
            )
        Thread(target=udp.serve_forever, daemon=True).start()
        print("ready", flush=True)
        tcp.serve_forever()


def query(address: str, transport: str) -> bool:
    kind = socket.SOCK_DGRAM if transport == "udp" else socket.SOCK_STREAM
    try:
        with socket.socket(socket.AF_INET, kind) as sock:
            sock.settimeout(1)
            sock.connect((address, 53))
            if transport == "udp":
                sock.sendall(QUERY)
                return sock.recv(512) == ANSWER
            sock.sendall(struct.pack("!H", len(QUERY)) + QUERY)
            with sock.makefile("rb") as stream:
                return (
                    stream.read(2) == struct.pack("!H", len(ANSWER))
                    and stream.read(len(ANSWER)) == ANSWER
                )
    except OSError:
        return False


if __name__ == "__main__":
    if sys.argv[1] == "serve":
        serve(sys.argv[2], sys.argv[3])
    else:
        raise SystemExit(0 if query(sys.argv[2], sys.argv[3]) else 1)
