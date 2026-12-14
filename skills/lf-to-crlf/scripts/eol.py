"""Preview or convert changed UTF-8 files in a Git worktree."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def git(*args, data=None):
    p = subprocess.run(["git", "--no-optional-locks", *args], input=data,
                       stdout=subprocess.PIPE, check=True)
    return p.stdout.decode().rstrip("\n")


def candidates(requested):
    records = git("status", "--porcelain=v1", "--no-renames", "-z", "-uall").split("\0")[:-1]
    if any(r[:2] in {"DD", "AU", "UD", "UA", "DU", "AA", "UU"} for r in records):
        raise SystemExit("resolve conflicts first")
    names = {r[3:] for r in records}
    if requested:
        wanted = {Path(n).as_posix() for n in requested}
        if not wanted <= names:
            raise SystemExit(f"not changed or outside scope: {sorted(wanted - names)}")
        names = wanted
    attrs = {n: {} for n in sorted(names)}
    if names:
        data = b"".join(n.encode() + b"\0" for n in attrs)
        fields = iter(git("check-attr", "-z", "--stdin", "text", "eol", "working-tree-encoding",
                          "filter", "binary", data=data).split("\0")[:-1])
        for name, key, value in zip(fields, fields, fields, strict=True):
            attrs[name][key] = value
    return attrs


def classify(path, attr, default):
    if path.is_symlink() or path.resolve() != path.absolute() or not path.is_file():
        return "non-file"
    if attr["text"] == "unset" or attr["binary"] == "set":
        return "binary"
    if any(attr[k] not in ("unspecified", "unset") for k in ("working-tree-encoding", "filter")):
        return "filter/encoding"
    data = path.read_bytes()
    if b"\0" in data:
        return "binary"
    try:
        data.decode("utf-8")
    except UnicodeError:
        return "non-utf8"
    bare = data.replace(b"\r\n", b"")
    if b"\r" in bare:
        return "bare-cr"
    if b"\n" not in bare:
        return "unchanged"
    if attr["eol"] == "lf" or (attr["eol"] != "crlf" and not default):
        return "policy"
    return hashlib.sha256(data).digest()


def convert(files):
    meta = git("rev-parse", "--absolute-git-dir")
    folder = Path(tempfile.mkdtemp(prefix="eol-", dir=meta))
    print(f"backup={folder}", flush=True)
    for path, sha in files.items():
        copy = folder / path
        copy.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, copy)
        if hashlib.sha256(copy.read_bytes()).digest() != sha:
            raise SystemExit(f"backup mismatch: {path}")
    for path, sha in files.items():
        original = (folder / path).read_bytes()
        result = original.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        if path.resolve() != path.absolute() or hashlib.sha256(path.read_bytes()).digest() != sha:
            raise SystemExit(f"changed during conversion: {path}")
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
            tmp = Path(f.name)
            f.write(result)
        try:
            shutil.copymode(path, tmp)
            os.replace(tmp, path)
            if path.read_bytes() != result:
                raise SystemExit(f"verify failed: {path}")
        finally:
            tmp.unlink(missing_ok=True)
    print(f"converted={len(files)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", metavar="KEY", help="apply preview")
    parser.add_argument("--manual", action="store_true", help="allow unspecified eol by request")
    parser.add_argument("--all", action="store_true", help="list every decision")
    parser.add_argument("paths", nargs="*", help="changed paths relative to repo root")
    args = parser.parse_args()
    os.chdir(git("rev-parse", "--show-toplevel"))
    auto = git("config", "--default=false", "--get", "core.autocrlf").lower()
    eol = git("config", "--default=native", "--get", "core.eol").lower()
    crlf = auto == "true" or (auto != "input" and (eol == "crlf" or (eol == "native" and os.name == "nt")))
    files, skipped = {}, Counter()
    for name, attrs in candidates(args.paths).items():
        path = Path(name)
        default = auto == "true" or (attrs["text"] in ("set", "auto") and crlf)
        reason = classify(path, attrs, default or args.manual)
        if isinstance(reason, bytes):
            files[path] = reason
            reason = "convert"
        else:
            skipped[reason] += 1
        if not args.write and (args.all or args.paths or (reason == "convert" and len(files) <= 20)):
            print(reason, json.dumps(name, ensure_ascii=False))
    key = hashlib.sha256()
    for path, sha in files.items():
        key.update(path.as_posix().encode() + b"\0" + sha)
    token = key.hexdigest()[:16]
    if args.write:
        if args.write != token or not files:
            raise SystemExit("stale or empty preview, scan again")
        convert(files)
    else:
        print(f"convert={len(files)} skip={dict(skipped)} key={token}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
