"""Write a validated MDP bundle to a new directory; no simulation execution."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from . import MdpBundle, generate_mdp
from ..json_io import read_json
from ..unpacker import SimulationRow
from ..unpacker.validation import ValidationError


def _write_bundle(bundle: MdpBundle, destination: Path) -> None:
    # Exclusive creation also rejects symlinks and existing empty directories.
    destination.mkdir(parents=True, exist_ok=False)
    created: list[Path] = []
    try:
        for name, content in bundle.files.items():
            path = destination / name
            with path.open("x", encoding="utf-8", newline="\n") as stream:
                created.append(path)
                stream.write(content)
    except BaseException:
        # Delete only files created by this call, never recursively remove a
        # directory or remove pre-existing content. Preserve the original error.
        for path in created:
            try:
                path.unlink()
            except OSError:
                pass
        try:
            destination.rmdir()
        except OSError:
            pass
        raise


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate provisional protein-in-water MDP files. No GROMACS, database, or network access.")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--settings", type=Path, help="camelCase simulation settings, including saved MDP choices")
    source.add_argument("--simulation-row", type=Path, help="one raw simulations JSON row to unpack before generation")
    parser.add_argument("--mdp-options", type=Path, help="optional local MDP overrides; otherwise use saved choices and versioned defaults")
    parser.add_argument("--output-dir", required=True, type=Path, help="new destination directory (must not already exist)")
    args = parser.parse_args(argv)
    try:
        overrides = None
        if args.mdp_options is not None:
            overrides = read_json(args.mdp_options)
            if not isinstance(overrides, dict):
                raise ValidationError("mdp_options must be a JSON object")
        settings = (SimulationRow.from_dict(read_json(args.simulation_row)).parameters
                    if args.simulation_row is not None else read_json(args.settings))
        bundle = generate_mdp(settings, overrides)
        _write_bundle(bundle, args.output_dir)
        print(json.dumps({"status": "generated", "output_directory": str(args.output_dir.absolute()),
                          "files": list(bundle.files), **bundle.metadata}, sort_keys=True, allow_nan=False))
        return 0
    except KeyboardInterrupt:
        print(json.dumps({"status": "interrupted"}), file=sys.stderr)
        return 130
    except (OSError, ValueError) as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
