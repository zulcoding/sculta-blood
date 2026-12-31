#!/usr/bin/env python3
"""Quiet Git working-tree scan: 0 clean, 1 possible secret, 2 scan error."""

import argparse
import codecs
import io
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


def generated_output(relative):
    # Only untracked files may qualify for these output exclusions.
    name = relative.name
    return relative.suffix in {".glb", ".png"} or (
        len(relative.parts) == 1
        and (name == "sculta-blood" or name.startswith(("out_", "out.")))
    )


def git(root, *args):
    return subprocess.run(
        ["git", *args], cwd=root, check=True, capture_output=True,
    ).stdout


def scan_file(path):
    with path.open("rb") as source:
        prefix = source.read(4)
        source.seek(0)
        # Check UTF-32 first: its little-endian BOM starts with the UTF-16 BOM.
        if prefix.startswith((codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)):
            encoding = "utf-32"
        elif prefix.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
            encoding = "utf-16"
        else:
            encoding = None
        lines = source if encoding is None else (
            line.encode("utf-8") for line in io.TextIOWrapper(source, encoding=encoding)
        )
        found = False
        # Do not short-circuit: later I/O or decoding failures must stay red.
        for line in lines:
            found |= PATTERN.search(line) is not None
        return found


def scan(root, required):
    pending = [root]
    seen_files = False
    found = False
    try:
        if root.is_symlink():
            return 2
        # Require a non-bare worktree with an empty prefix (its exact root).
        if git(root, "rev-parse", "--is-inside-work-tree", "--show-prefix") != b"true\n\n":
            return 2
        tracked = {
            Path(os.fsdecode(name))
            for name in git(root, "ls-files", "--cached", "-z").split(b"\0")
            if name
        }
        if not tracked:
            return 2
        missing = tracked | set(required)
        while pending:
            with os.scandir(pending.pop()) as entries:
                for entry in entries:
                    path = Path(entry.path)
                    relative = path.relative_to(root)
                    if relative == Path(".git"):
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        pending.append(path)
                    elif entry.is_file(follow_symlinks=False):
                        if relative not in tracked and generated_output(relative):
                            continue
                        found |= scan_file(path)
                        seen_files = True
                        missing.discard(relative)
                    else:
                        # Do not silently skip symlinks or unsupported file types.
                        return 2
    except (OSError, UnicodeError, subprocess.CalledProcessError):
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
        check(root, 2)  # a non-repository is not clean
        git(root, "init", "--quiet", "--template=")
        (root / ".git" / "internal").write_bytes(markers[0])
        for output in ("sculta-blood", "out_dsl_report.txt", "out.glb", "mesh.glb", "sheet.png"):
            (root / output).write_bytes(markers[0])
        check(root, 2)  # scanning only excluded entries is not clean
        clean = root / "clean.txt"
        clean.write_bytes(b"synthetic, non-secret content\n")
        git(root, "add", "--force", "--", clean.name)
        check(root, 0, ["clean.txt"])
        check(root, 2, ["clean.txt", "missing.txt"])
        nested = root / ".nested"
        nested.mkdir()
        check(nested, 2)  # Git must not silently use a parent repository
        for name, header in (
            ("mesh.glb", b"glTF\x02\x00\x00\x00"),
            ("sheet.png", b"\x89PNG\r\n\x1a\n"),
            ("sculta-blood", b"\x7fELF"),
            ("out_dsl_report.txt", b"synthetic report: "),
            ("out.glb", b"glTF\x02\x00\x00\x00"),
        ):
            asset = root / name
            payload = header + b"non-secret content\n"
            asset.write_bytes(payload)
            git(root, "add", "--force", "--", name)
            check(root, 0)
            asset.write_bytes(header + markers[0] + b"\n")
            check(root, 1)
            asset.unlink()
            check(root, 2)  # a missing tracked output must not be ignored
            asset.write_bytes(payload)
        encoded = nested / "encoded.txt"
        for bom, encoding in (
            (codecs.BOM_UTF16_LE, "utf-16-le"),
            (codecs.BOM_UTF16_BE, "utf-16-be"),
            (codecs.BOM_UTF32_LE, "utf-32-le"),
            (codecs.BOM_UTF32_BE, "utf-32-be"),
        ):
            clean_text = "Synthetic, non-secret content.\n".encode(encoding)
            encoded.write_bytes(bom + clean_text)
            check(root, 0)
            for marker in markers:
                encoded.write_bytes(bom + clean_text + marker.decode().encode(encoding))
                check(root, 1)
            encoded.write_bytes(bom + clean_text + b"\xff")
            check(root, 2)
        encoded.unlink()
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
            root.chmod(0)
            try:
                check(root, 2)
            finally:
                root.chmod(0o700)
        invalid_link = nested / "symlink"
        invalid_link.symlink_to(root / "missing")
        check(root, 2)
        invalid_link.unlink()
        (root / ".git" / "index").write_bytes(b"invalid Git index\n")
        check(root, 2)  # enumeration failure must not fall back to a clean scan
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
        except (OSError, RuntimeError, subprocess.CalledProcessError):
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
