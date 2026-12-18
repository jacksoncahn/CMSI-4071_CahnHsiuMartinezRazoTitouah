"""Fetch the checksum-pinned 1AKI structure separately from offline demo runs."""

from __future__ import annotations

import hashlib
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from ..json_io import write_json


PDB_URL = "https://files.rcsb.org/download/1AKI.pdb"
PDB_SHA256 = "c75d7a689617248cdd92dc6633531d2506fb9bef1e6e21e26c8f579ae6955abb"
MAX_DOWNLOAD_BYTES = 2 * 1024 * 1024


def validate_input(path: Path) -> bytes:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_DOWNLOAD_BYTES:
        raise ValueError("Missing or invalid 1AKI.pdb; fetch a fresh input directory")
    content = path.read_bytes()
    if hashlib.sha256(content).hexdigest() != PDB_SHA256:
        raise ValueError("1AKI.pdb SHA-256 mismatch; fetch a fresh input directory")
    return content


def fetch_inputs(directory: Path) -> dict:
    directory.mkdir(parents=True, exist_ok=False)
    receipt = {"format": "md-queuey.lysozyme-inputs.v1", "status": "downloading",
               "url": PDB_URL, "sha256": PDB_SHA256, "error": None}
    try:
        request = Request(PDB_URL, headers={"User-Agent": "md-queuey-lysozyme-demo/0.1"})
        with urlopen(request, timeout=60) as response:
            content = response.read(MAX_DOWNLOAD_BYTES + 1)
        if len(content) > MAX_DOWNLOAD_BYTES or hashlib.sha256(content).hexdigest() != PDB_SHA256:
            raise ValueError("Downloaded 1AKI.pdb size or SHA-256 mismatch")
        with (directory / "1AKI.pdb").open("xb") as stream:
            stream.write(content)
        receipt.update(status="complete", bytes=len(content))
    except (OSError, ValueError) as exc:
        receipt.update(status="failed", error=str(exc))
        if isinstance(exc, HTTPError):
            # urlopen raises before entering the response context manager.
            exc.close()
        raise
    except KeyboardInterrupt:
        receipt.update(status="interrupted", error="Download interrupted")
        raise
    finally:
        write_json(directory / "inputs-manifest.json", receipt)
    return receipt
