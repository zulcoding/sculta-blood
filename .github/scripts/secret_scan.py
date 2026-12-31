#!/usr/bin/env python3
"""Quiet working-tree scan: 0 clean, 1 possible secret, 2 scan error."""

import argparse
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

PATTERN = re.compile(
    rb"sk-[A-Za-z0-9_-]{20,}|ghp_[A-Za-z0-9]{20,}|"
    rb"github_pat_[A-Za-z0-9_]{20,}|"
    rb"-----BEGIN (?:[A-Z0-9-]+ )*PRIVATE KEY(?: BLOCK)?-----"
)
MESSAGES = (
    "Secret scan clean.",
    "Secret scan failed: possible secret found.",
    "Secret scan failed: could not complete the expected tree scan.",
)


def excluded(relative):
    # Generated outputs and executable live at the checkout root.
    name = relative.name
    return relative.suffix in {".glb", ".png"} or (
        len(relative.parts) == 1
        and (name == "sculta-blood" or name.startswith(("out_", "out.")))
    )


def scan(root, required):
    if root.is_symlink():
        return 2
    pending = [root]
    seen_files = False
    missing = set(required)
    found = False
    try:
        while pending:
            with os.scandir(pending.pop()) as entries:
                for entry in entries:
                    path = Path(entry.path)
                    relative = path.relative_to(root)
                    if entry.name == ".git":
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        pending.append(path)
                    elif entry.is_file(follow_symlinks=False):
                        if excluded(relative):
                            continue
                        with path.open("rb") as source:
                            # Continue scanning after a match so I/O errors cannot
                            # be mistaken for a completed scan.
                            for line in source:
                                if PATTERN.search(line):
                                    found = True
                        seen_files = True
                        missing.discard(relative)
                    else:
                        # Do not silently skip symlinks or unsupported file types.
                        return 2
    except OSError:
        return 2
    if not seen_files or missing:
        return 2
    return int(found)


def self_test():
    script = Path(__file__).resolve()

    def check(root, expected, required=()):
        result = subprocess.run(
            [sys.executable, str(script), str(root), *map(str, required)],
            capture_output=True,
        )
        # Accept only the fixed message: neither matched content, its filename,
        # nor any exception detail may be forwarded by the CLI.
        if (result.returncode != expected or result.stderr
                or result.stdout != (MESSAGES[expected] + "\n").encode()):
            raise RuntimeError("unexpected scanner status or output")

    # Construct fakes in pieces so the test and scanner source can be scanned.
    markers = (
        b"sk-" + b"project_" + b"A" * 32,
        b"ghp_" + b"B" * 32,
        b"github_pat_" + b"C_" * 16,
        b"-----BEGIN " + b"OPENSSH PRIVATE KEY-----",
    )
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        check(root / "missing", 2)
        check(root, 2)  # existing but empty is not clean
        (root / ".git").mkdir()
        (root / ".git" / "internal").write_bytes(markers[0])
        for output in ("sculta-blood", "out_dsl_report.txt", "out.glb", "mesh.glb", "sheet.png"):
            (root / output).write_bytes(markers[0])
        check(root, 2)  # scanning only excluded entries is not clean
        clean = root / "clean.txt"
        clean.write_bytes(b"synthetic, non-secret content\n")
        check(root, 0, ["clean.txt"])
        check(root, 2, ["clean.txt", "missing.txt"])
        nested = root / ".nested"
        nested.mkdir()
        for marker in markers:
            fixture = nested / marker.decode()
            fixture.write_bytes(b"line containing synthetic marker: " + marker + b"\n")
            check(root, 1)
            fixture.unlink()
        if os.geteuid() != 0:
            clean.chmod(0)
            try:
                check(root, 2)
            finally:
                clean.chmod(0o600)
            (nested / "clean.txt").write_bytes(b"synthetic content\n")
            nested.chmod(0)
            try:
                check(root, 2)
            finally:
                nested.chmod(0o700)
        (nested / "symlink").symlink_to(root / "missing")
        check(root, 2)
    print("Secret scanner self-test passed.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("root", type=Path, nargs="?")
    parser.add_argument("required", type=Path, nargs="*")
    args = parser.parse_args()
    if args.self_test and args.root is None:
        try:
            self_test()
        except (OSError, RuntimeError):
            print("Secret scanner self-test failed.")
            return 2
        return 0
    if args.self_test or args.root is None:
        parser.error("provide --self-test or a root directory")
    status = scan(args.root, args.required)
    print(MESSAGES[status])
    return status


if __name__ == "__main__":
    sys.exit(main())
