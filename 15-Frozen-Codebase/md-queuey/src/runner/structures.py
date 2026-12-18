"""Acquire one PDB over a short-lived, outbound HTTPS connection to RCSB."""

from __future__ import annotations

import hashlib
import math
import re
from http.client import HTTPException, HTTPSConnection
from pathlib import Path
from typing import Any

from .gromacs import GromacsFailure


MAX_PDB_BYTES = 16 * 1024 * 1024
HOST = "files.rcsb.org"


def download_pdb(protein_id: str) -> bytes:
    if not re.fullmatch(r"[1-9][A-Za-z0-9]{3}", protein_id):
        raise GromacsFailure("Invalid PDB identifier")
    connection = HTTPSConnection(HOST, timeout=60)
    try:
        connection.request("GET", f"/download/{protein_id.upper()}.pdb",
                           headers={"Connection": "close", "User-Agent": "md-queuey/0.1"})
        with connection.getresponse() as response:
            if response.status != 200:
                raise GromacsFailure(f"RCSB returned HTTP {response.status} for {protein_id}.pdb")
            expected = response.length
            if expected is not None and expected > MAX_PDB_BYTES:
                raise GromacsFailure("RCSB structure exceeds the download size limit")
            data = response.read(MAX_PDB_BYTES + 1)
            if len(data) > MAX_PDB_BYTES or (expected is not None and len(data) != expected):
                raise GromacsFailure("Oversized or incomplete RCSB structure")
            return data
    except (HTTPException, OSError) as exc:
        raise GromacsFailure(f"RCSB download failed for {protein_id}: {exc}") from exc
    finally:
        connection.close()


def prepare_input(directory: Path, settings: dict[str, Any], report: dict[str, Any]) -> str:
    protein_id = settings["proteinId"].upper()
    data = download_pdb(protein_id)
    report["input"] = {"protein_id": protein_id, "sha256": hashlib.sha256(data).hexdigest(),
                       "bytes": len(data), "url": f"https://{HOST}/download/{protein_id}.pdb"}
    with (directory / "input.pdb").open("xb") as stream:
        stream.write(data)
    atoms = models = 0
    cleaned = []
    for line in data.splitlines():
        record = line[:6].strip()
        if record == b"HEADER" and line[62:66].strip() and line[62:66].upper() != protein_id.encode():
            raise GromacsFailure("Downloaded PDB header does not match the requested protein")
        if record == b"MODEL":
            models += 1
            if models > 1:
                raise GromacsFailure("Multiple PDB models require an explicit model selection")
        if record in (b"ATOM", b"HETATM"):
            if settings["cleanProtein"] and line[17:20].strip() in (b"HOH", b"WAT", b"DOD"):
                continue
            try:
                coordinates = [float(line[start:start + 8]) for start in (30, 38, 46)]
            except ValueError as exc:
                raise GromacsFailure("Invalid PDB coordinates") from exc
            if not all(math.isfinite(number) for number in coordinates):
                raise GromacsFailure("Nonfinite PDB coordinates")
            if record == b"ATOM":
                atoms += 1
        cleaned.append(line)
    if not atoms:
        raise GromacsFailure("Downloaded PDB contains no protein atom coordinates")
    if not settings["cleanProtein"]:
        return "input.pdb"
    with (directory / "clean.pdb").open("xb") as stream:
        stream.write(b"\n".join(cleaned) + b"\n")
    return "clean.pdb"
