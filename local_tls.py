"""Issue a LAN certificate. The signing key exists only during issuance."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import os

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID


def credentials(folder, address):
    directory = Path(folder) / f"tls-{address}"
    directory.mkdir(mode=0o700, exist_ok=True)
    public = directory / "TaskVI.cer"
    certificate = directory / "server.pem"
    private = directory / "server.key"
    now = datetime.now(timezone.utc)
    if not all(path.exists() for path in (public, certificate, private)):
        root_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        server_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"Task VI Home {address}")])
        subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, str(address))])

        def builder(name, key, days):
            return (x509.CertificateBuilder().issuer_name(issuer).subject_name(name)
                    .public_key(key.public_key()).serial_number(x509.random_serial_number())
                    .not_valid_before(now - timedelta(minutes=10))
                    .not_valid_after(now + timedelta(days=days)))

        root = (builder(issuer, root_key, 366)
                .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
                .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, None, None), critical=True)
                .add_extension(x509.SubjectKeyIdentifier.from_public_key(root_key.public_key()), critical=False)
                .sign(root_key, hashes.SHA256()))
        leaf = (builder(subject, server_key, 365)
                .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
                .add_extension(x509.SubjectAlternativeName([x509.IPAddress(address)]), critical=False)
                .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
                .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(root_key.public_key()), critical=False)
                .sign(root_key, hashes.SHA256()))
        with open(private, "wb", opener=lambda path, flags: os.open(path, flags, 0o600)) as key_file:
            key_file.write(server_key.private_bytes(serialization.Encoding.PEM,
                           serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        certificate.write_bytes(leaf.public_bytes(serialization.Encoding.PEM))
        public.write_bytes(root.public_bytes(serialization.Encoding.DER))
    leaf = x509.load_pem_x509_certificate(certificate.read_bytes())
    if leaf.not_valid_after_utc <= now:
        raise SystemExit(f"Certificate expired. Rename {directory} and restart to issue a new one.")
    print(f"Transfer only this public certificate to your phones: {public}")
    print(f"Server certificate expires {leaf.not_valid_after_utc.date()}")
    return str(certificate), str(private)
