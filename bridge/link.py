"""One owner for each transport. The MCP process never gets the pairing keys."""

import datetime as dt
import hmac
import ipaddress
import json
import secrets
import ssl
import zlib

PREFIX = b"PO1 "
MAX_TRANSFER = 900000
DEVICE = "TOKI-S3"


def device_status(meta):
    """Recognize the current device and the original 0.2 wire format."""
    if meta.get("event") != "status":
        return None
    if meta.get("device") == DEVICE:
        return meta
    # Require the complete peripheral signature on the older protocol. Preserve
    # the reported firmware version so an upgrade is never implied by the alias.
    if (
        meta.get("fw") == "pocket-0.2"
        and meta.get("device")
        and all(meta.get(field) is True for field in ("pca9557", "es7210", "es8311"))
        and "panel" in meta
        and "touch" in meta
    ):
        return {**meta, "device": DEVICE}
    return None


def packet(message):
    line = (
        PREFIX
        + json.dumps(
            message, separators=(",", ":"), ensure_ascii=False, allow_nan=False
        ).encode()
        + b"\n"
    )
    if len(line) > 3540:
        raise ValueError("command too long")
    return line


def read_event(f):
    line = f.readline(4096)
    if not line:
        raise EOFError
    if not line.startswith(PREFIX) or not line.endswith(b"\n"):
        return {}, b""
    meta = json.loads(line[len(PREFIX) :])
    if not isinstance(meta, dict):
        raise ValueError("invalid event")
    size = meta.get("size", 0)
    if not isinstance(size, int) or size < 0 or size > MAX_TRANSFER:
        raise ValueError("size")
    payload = bytearray()
    while len(payload) < size:
        block = f.read(min(size - len(payload), 8192))
        if not block:
            raise EOFError
        payload.extend(block)
    if size and zlib.crc32(payload) != meta["crc"]:
        raise ValueError("bad media CRC")
    return meta, bytes(payload)


class SerialIO:
    def __init__(self, port, baud=921600):
        import serial

        self.io = serial.Serial(
            port=None, baudrate=baud, timeout=0.5, write_timeout=3, exclusive=True
        )
        self.io.port = port
        self.io.dtr = False
        self.io.rts = False
        self.io.open()
        self.buffer = bytearray()

    def readline(self, limit):
        while True:
            line, sep, rest = self.buffer.partition(b"\n")
            if sep:
                if len(line) >= limit:
                    raise ValueError("line too long")
                self.buffer = bytearray(rest)
                return line + sep
            if len(self.buffer) > limit:
                raise ValueError("line too long")
            self.buffer += self.io.read(max(1, min(8192, self.io.in_waiting)))

    def read(self, size):
        if self.buffer:
            data = self.buffer[:size]
            del self.buffer[:size]
            return data
        return self.io.read(size)

    def sendall(self, data):
        if self.io.write(data) != len(data):
            raise IOError("short serial write")

    def close(self):
        self.io.close()


def provision(directory, host, rotate=False):
    """A private root signs a single server for this pairing; only the leaf key persists."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

    config = directory / "pair.json"
    if config.exists() and not rotate:
        data = json.loads(config.read_text())
        if data["host"] != host:
            raise ValueError("use pair for the new host")
        return data
    addr = ipaddress.IPv4Address(host)
    if (
        not addr.is_private
        or addr.is_unspecified
        or addr.is_multicast
        or addr.is_link_local
    ):
        raise ValueError("use a specific private LAN address")
    now = dt.datetime.now(dt.timezone.utc)
    pem = serialization.Encoding.PEM
    ca_key = ec.generate_private_key(ec.SECP256R1())
    leaf_key = ec.generate_private_key(ec.SECP256R1())

    def name(cn):
        return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])

    def base(cn, key):
        return (
            x509.CertificateBuilder()
            .issuer_name(name("Toki local CA"))
            .subject_name(name(cn))
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - dt.timedelta(days=1))
            .not_valid_after(now + dt.timedelta(days=730))
        )

    root = (
        base("Toki local CA", ca_key)
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), True)
        .sign(ca_key, hashes.SHA256())
    )
    leaf = (
        base(host, leaf_key)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), True)
        .add_extension(
            x509.SubjectAlternativeName([x509.IPAddress(addr), x509.DNSName(host)]),
            False,
        )
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), False)
        .sign(ca_key, hashes.SHA256())
    )
    data = {
        "host": host,
        "port": 19443,
        "ca": root.public_bytes(pem).decode(),
        "token": secrets.token_hex(32),
    }
    (directory / "server.pem").write_bytes(leaf.public_bytes(pem))
    (directory / "key.pem").write_bytes(
        leaf_key.private_bytes(
            pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
    )
    config.write_text(json.dumps(data))
    return data


def server_tls(directory):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(directory / "server.pem", directory / "key.pem")
    return ctx


def authenticate(f, token):
    j, data = read_event(f)
    if (
        j.get("event") != "auth"
        or data
        or not hmac.compare_digest(j.get("token", ""), token)
    ):
        raise ValueError("not paired")
