"""The SSH host key is created once and reused, so the decoy keeps the same fingerprint across restarts
(a changing fingerprint would look suspicious)."""

import os
from pathlib import Path

import asyncssh

from .config import data_dir


def load_host_key(path: Path | None = None) -> asyncssh.SSHKey:
    key_path = path or Path(data_dir()) / "host_rsa_key.pem"
    if not key_path.exists():
        key = asyncssh.generate_private_key("ssh-rsa", key_size=2048)
        key_path.write_bytes(key.export_private_key("pkcs1-pem"))
        os.chmod(key_path, 0o600)
    return asyncssh.import_private_key(key_path.read_bytes())
