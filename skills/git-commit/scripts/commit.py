"""Compact review and confirmed, scoped Git commits. Python 3.12+."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def git(*args, data=None):
    p = subprocess.run(["git", "--no-optional-locks", "--literal-pathspecs", *args],
                       input=data, capture_output=True)
    if p.returncode:
        detail = (p.stdout + p.stderr).decode("utf-8", "replace").strip()
        raise SystemExit(detail[-1200:] or f"git {args[0]} failed ({p.returncode})")
    return p.stdout


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def scan():
    raw = git("status", "--porcelain=v2", "--branch", "--no-renames", "-z",
              "-uall", "--ignore-submodules=none")
    items = {}
    for line in raw.decode().split("\0")[:-1]:
        if line.startswith("# branch.oid "):
            head = line.split()[-1]
        elif line.startswith("# branch.head "):
            branch = line.split()[-1]
        elif line.startswith("# "):
            continue
        else:
            if line.startswith("? "):
                xy, name = "??", line[2:]
            elif line.startswith("1 "):
                _, xy, sub, *modes, name = line.split(" ", 8)
                if sub != "N..." or "160000" in modes:
                    raise SystemExit(f"submodule: {name}")
            else:
                raise SystemExit(f"conflict or unsupported status: {line[:180]}")
            path = Path(name)
            if name in items or path.is_symlink() or path.resolve() != path.absolute():
                raise SystemExit(f"ambiguous path or link: {name}")
            if path.exists() and not path.is_file():
                raise SystemExit(f"not a regular file: {name}")
            items[name] = (xy, digest(path) if path.exists() else None)
    key = hashlib.sha256(raw + json.dumps(items).encode()).hexdigest()[:16]
    return key, branch, head, items


def backup(folder, head, items):
    # Preserve both versions of partially staged files, including exact worktree bytes.
    patch = folder / "index.patch"
    git("diff", "--cached", "--binary", "--full-index", "--no-renames",
        "--no-ext-diff", "--no-textconv", "--default-prefix", f"--output={patch}")
    if patch.stat().st_size:
        git("apply", "--cached", "--check", "--reverse", patch)
    elif any(xy[0] not in ".?" for xy, _ in items.values()):
        raise SystemExit("missing index patch")
    for name, (_, expected) in items.items():
        if expected is not None:
            dest = folder / "work" / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(name, dest)
            if digest(dest) != expected:
                raise SystemExit(f"backup mismatch: {name}")
    manifest = json.dumps(dict(head=head, files=items), ensure_ascii=False, indent=2)
    (folder / "manifest.json").write_bytes(manifest.encode())


def plan(groups, items):
    names = list(items)
    staged = {n for n, (xy, _) in items.items() if xy[0] not in ".?"}
    messages = sys.stdin.buffer.read().decode("utf-8-sig").replace("\r\n", "\n").strip()
    parts = messages.split("\n---\n")
    if len(groups) != len(parts) or "\0" in messages or "\r" in messages:
        raise SystemExit("expected one UTF-8 message per group, separated by ---")
    used = set()
    result = []
    for i, (group, text) in enumerate(zip(groups, parts)):
        ids = [int(v) for v in group.split(",")]
        if not text.strip() or any(v < 1 or v > len(names) for v in ids):
            raise SystemExit("empty message or invalid file id")
        chosen = {names[v - 1] for v in ids}
        if used & chosen or len(chosen) != len(ids):
            raise SystemExit("duplicate file id")
        if i == 0 and not staged <= chosen:
            raise SystemExit("include all staged files in group 1 or stop")
        used.update(chosen)
        result.append((chosen, chosen - staged, (text.strip() + "\n").encode()))
    return result


def execute(folder, batches, branch, head, remaining):
    for i, (chosen, to_add, message) in enumerate(batches, 1):
        msg = folder / f"message-{i}.txt"
        msg.write_bytes(message)
        if to_add:
            paths = b"".join(n.encode() + b"\0" for n in sorted(to_add))
            git("add", "--pathspec-from-file=-", "--pathspec-file-nul", data=paths)
        actual = git("diff", "--cached", "--name-only", "--no-renames", "-z")
        if set(actual.decode().split("\0")[:-1]) != chosen:
            raise SystemExit("index scope mismatch")
        tree = git("write-tree").strip().decode()
        _, ref, base, current = scan()
        if (ref, base) != (branch, head) or current.keys() != remaining.keys():
            raise SystemExit("HEAD or file list changed")
        for n, entry in remaining.items():
            if current[n][1] != entry[1] or (n not in to_add and current[n] != entry):
                raise SystemExit(f"changed during staging: {n}")
        git("commit", "-F", msg)
        oid, parent, saved = git("log", "-1", "--format=%H%x00%P%x00%T").decode().strip().split("\0")
        print(f"commit {oid[:12]} files={len(chosen)}", flush=True)
        if saved != tree or parent != ("" if head == "(initial)" else head):
            raise SystemExit("commit tree or parent differs, inspect HEAD")
        head = oid
        for n in chosen:
            xy, sha = remaining.pop(n)
            if xy[0] not in ".?" and xy[1] != ".":
                remaining[n] = ("." + xy[1], sha)
        _, ref, base, current = scan()
        if (ref, base, current) != (branch, head, remaining):
            raise SystemExit("unexpected changes after commit, inspect HEAD and status")
    print(f"remaining={len(remaining)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all", action="store_true", help="show all rows")
    parser.add_argument("--apply", metavar="KEY", help="confirmed review key, messages on stdin")
    parser.add_argument("groups", nargs="*", help="one comma-separated ID list per commit")
    args = parser.parse_args()
    os.chdir(git("rev-parse", "--show-toplevel").decode().rstrip("\n"))
    key, branch, head, items = scan()
    if not args.apply:
        if args.groups:
            parser.error("groups require --apply")
        print(f"{branch}@{head[:10]} files={len(items)} key={key}")
        for i, (name, (xy, _)) in enumerate(items.items(), 1):
            if i > 30 and not args.all:
                print(f"+{len(items)-30} more (--all)")
                break
            print(i, xy, json.dumps(name, ensure_ascii=False))
        if items:
            for label, flags in [("index", ["--cached"]), ("work", [])]:
                stat = git("diff", "--shortstat", *flags).decode().strip()
                if stat:
                    print(label, stat)
        return
    if args.apply != key or not args.groups:
        raise SystemExit("stale review or missing groups, scan again")
    meta = Path(git("rev-parse", "--absolute-git-dir").decode().rstrip("\n"))
    markers = ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge",
               "rebase-apply", "sequencer", "index.lock")
    if any((meta / marker).exists() for marker in markers):
        raise SystemExit("Git operation in progress")
    batches = plan(args.groups, items)
    folder = Path(tempfile.mkdtemp(prefix="commit-", dir=meta))
    try:
        backup(folder, head, items)
        if scan()[0] != key:
            raise SystemExit("changed during backup, scan again")
        execute(folder, batches, branch, head, items.copy())
        shutil.rmtree(folder)
    except BaseException:
        print(f"inspect HEAD and index, backup dir={folder}", file=sys.stderr)
        raise


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as exc:
        sys.exit(str(exc))
