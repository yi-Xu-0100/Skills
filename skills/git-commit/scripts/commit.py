"""Compact review and confirmed, scoped Git commits. Python 3.12+."""
import argparse
from contextlib import chdir
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import stat
import subprocess
import sys


def git(*args, data=None, output=None):
    command = ["git", "--no-optional-locks"]
    checking_ignore = args[0] == "check-ignore"
    if not checking_ignore:
        command.append("--literal-pathspecs")
    p = subprocess.run([*command, *args], input=data,
                       stdout=output if output is not None else subprocess.PIPE,
                       stderr=subprocess.PIPE)
    if p.returncode and not (checking_ignore and p.returncode == 1):
        detail = ((p.stdout or b"") + p.stderr).decode("utf-8", "replace").strip()
        raise SystemExit(detail[-1200:] or f"git {args[0]} failed ({p.returncode})")
    return p.stdout


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


ISOLATION = ".agent-test"
BACKUP_PARENT = Path(ISOLATION) / "git-commit"


def isolation_name(name):
    top = name.split(b"/", 1)[0]
    if os.name == "nt":
        top = top.lower().rstrip(b" .")
    return top == ISOLATION.encode()


def plain_path(path, *, directory=True, missing=False):
    """Inspect each ancestor before its child without resolving through links."""
    for part in (*reversed(path.parents), path):
        try:
            info = part.lstat()
        except FileNotFoundError:
            if missing:
                return None
            raise
        expected = stat.S_ISDIR if part != path or directory else stat.S_ISREG
        if (not expected(info.st_mode) or
                getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise SystemExit(f"not a plain path (link, junction or wrong type): {part}")
    return info.st_dev, info.st_ino


def check_isolation(root, relative, items=(), count=1):
    ignore = root / ".gitignore"
    if (plain_path(ignore, directory=False, missing=True) is None or
            not any(line.rstrip(b" ") == b"/.agent-test/"
                    for line in ignore.read_bytes().removeprefix(b"\xef\xbb\xbf").splitlines())):
        raise SystemExit(f"add /.agent-test/ to {ignore}, then preview again")
    # Check Windows case aliases independently of Git core.ignoreCase.
    tracked = git("ls-files", "-z", "--full-name")
    if any(isolation_name(name) for name in tracked.split(b"\0")[:-1]):
        raise SystemExit(f"tracked paths under {root / ISOLATION}; inspect the index")
    if os.name == "nt":
        with os.scandir(root) as entries:
            if any(e.name != ISOLATION and isolation_name(e.name.encode()) for e in entries):
                raise SystemExit(f"ambiguous spelling for {root / ISOLATION}")
    plain_path(root / relative, missing=True)
    dirs = [*reversed(relative.parents[:-1]), relative, relative / "work"]
    files = [relative / "index.patch", relative / "manifest.json"]
    files.extend(relative / f"message-{i}.txt" for i in range(1, count + 1))
    files.extend(relative / "work" / name for name in items)
    if any(not p.is_relative_to(relative) or ".." in p.parts for p in files):
        raise SystemExit(f"backup path escapes its batch: {root / relative}")
    names = [p.as_posix() + "/" for p in dirs] + [p.as_posix() for p in files]
    paths = [name.encode() for name in names]
    # check-ignore uses literal pathnames but rejects the global --literal-pathspecs flag.
    # -n reports nonmatches and -v lets us reject explicit negations.
    raw = git("check-ignore", "--no-index", "-z", "-v", "-n", "--stdin",
              data=b"\0".join(paths) + b"\0")
    fields = raw.split(b"\0")[:-1]
    if len(fields) != 4 * len(paths):
        raise SystemExit(f"cannot verify ignore rules for {root / relative}")
    for i, name in enumerate(paths):
        source, _, pattern, matched = fields[4 * i:4 * i + 4]
        if matched != name or not source or not pattern or pattern.startswith(b"!"):
            raise SystemExit(f"not ignored: {root / names[i]}; fix .gitignore and preview again")


def index_links():
    links = {}
    for row in git("ls-files", "--stage", "-z").split(b"\0")[:-1]:
        if row.startswith(b"160000 "):
            info, name = row.split(b"\t", 1)
            _, oid, stage = info.split()
            if stage != b"0":
                raise SystemExit(f"unmerged gitlink: {name!r}")
            links[name.decode()] = oid.decode()
    return links


def child_state(name):
    path = Path(name).absolute()
    if plain_path(path, missing=True) is None or not (path / ".git").exists():
        return None
    with chdir(path):
        if Path(git("rev-parse", "--show-toplevel").decode().rstrip("\n")) != path:
            raise SystemExit(f"unexpected submodule root: {path}")
        try:
            return scan()
        except SystemExit as exc:
            raise SystemExit(f"{path}: {exc}") from None


def scan():
    links = index_links()
    children = {name: child_state(name) for name in links}
    old_links = links.copy()
    raw = git("status", "--porcelain=v2", "--branch", "--no-renames", "-z",
              "-uall", "--ignore-submodules=dirty")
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
                    if name not in links or modes[:2] != ["160000", "160000"]:
                        raise SystemExit(f"inspect submodule addition/deletion/type change: {name}")
                    old_links[name] = modes[3]
                    continue
            else:
                raise SystemExit(f"conflict or unsupported status: {line[:180]}")
            if isolation_name(name.encode()):
                raise SystemExit(f"isolation path appeared in Git status: {name}")
            path = Path(name)
            if name in items or path.is_symlink() or path.resolve() != path.absolute():
                raise SystemExit(f"ambiguous path or link: {name}")
            if path.exists() and not path.is_file():
                raise SystemExit(f"not a regular file: {name}")
            items[name] = (xy, digest(path) if path.exists() else None)
    modules = {}
    for name, index in links.items():
        child = children[name]
        old = old_links[name]
        tip = child[2] if child else None
        dirty = bool(child and child[3])
        if not child or old != index or tip != index or dirty:
            modules[name] = dict(old=old, index=index, tip=tip, dirty=dirty,
                                 key=child[0] if child else None)
            xy = ("M" if old != index else ".") + ("M" if dirty or tip != index else ".")
            items[name] = (xy, "gitlink:" + (tip or "uninitialized"))
    snapshot = json.dumps([str(Path.cwd()), items, modules]).encode()
    key = hashlib.sha256(raw + snapshot).hexdigest()[:16]
    return key, branch, head, items, modules, children


def show_modules(modules, children, prefix=Path()):
    for name, link in modules.items():
        path = prefix / name
        child = children[name]
        label = json.dumps(path.as_posix(), ensure_ascii=False)
        old, index, tip = link["old"], link["index"], link["tip"]
        summary = f"sub {label} base={old[:12]} index={index[:12]}"
        if not child:
            print(summary, "uninitialized")
            continue
        _, branch, _, changes, nested, descendants = child
        states = [xy for n, (xy, _) in changes.items() if n not in nested]
        staged = sum(x[0] not in ".?" for x in states)
        work = sum(x[1] not in ".?" for x in states)
        print(summary, f"HEAD={tip} {branch} staged={staged} work={work} new={states.count('??')} links={len(nested)}")
        show_modules(nested, descendants, path)


def confirm_links(pins, batches, items, modules):
    names = list(items)
    selected = set().union(*(group for group, _, _ in batches)) & modules.keys()
    expected = {}
    for pin in pins:
        number, _, oid = pin.partition("=")
        i = int(number) - 1
        if not 0 <= i < len(names) or names[i] in expected:
            raise SystemExit("invalid or duplicate --link ID=OID")
        expected[names[i]] = oid
    if selected != expected.keys():
        raise SystemExit("each selected gitlink requires --link ID=FULL_OID; no extra pins")
    for name in selected:
        link = modules[name]
        if not link["tip"] or link["dirty"]:
            raise SystemExit(f"uninitialized or dirty submodule: {name}; finish child first")
        if link["index"] not in (link["old"], link["tip"]) or expected[name] != link["tip"]:
            raise SystemExit(f"gitlink target or staged pointer differs: {name}")
    return expected


def backup(folder, head, items, require_folder, modules):
    # Preserve both versions of partially staged files, including exact worktree bytes.
    patch = folder / "index.patch"
    require_folder()
    with patch.open("xb") as output:
        git("diff", "--cached", "--binary", "--full-index", "--no-renames",
            "--ignore-submodules=none", "--submodule=short",
            "--no-ext-diff", "--no-textconv", "--default-prefix", output=output)
    if patch.stat().st_size:
        git("apply", "--cached", "--check", "--reverse", patch)
    elif any(xy[0] not in ".?" for xy, _ in items.values()):
        raise SystemExit("missing index patch")
    for name, (_, expected) in items.items():
        if expected is not None and name not in modules:
            dest = folder / "work" / name
            require_folder()
            plain_path(dest, directory=False, missing=True)
            dest.parent.mkdir(parents=True, exist_ok=True)
            plain_path(dest.parent)
            source = Path(name).absolute()
            plain_path(source, directory=False)
            with source.open("rb") as reader, dest.open("xb") as writer:
                shutil.copyfileobj(reader, writer)
            shutil.copystat(source, dest, follow_symlinks=False)
            if digest(dest) != expected:
                raise SystemExit(f"backup mismatch: {name}")
    files = {n: entry for n, entry in items.items() if n not in modules}
    manifest = json.dumps(dict(head=head, files=files, gitlinks=modules), ensure_ascii=False, indent=2)
    require_folder()
    with (folder / "manifest.json").open("xb") as output:
        output.write(manifest.encode())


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


def verify_signed_commit(oid, required):
    headers = git("cat-file", "commit", oid).split(b"\n\n", 1)[0].splitlines()
    signed = any(h.startswith((b"gpgsig ", b"gpgsig-sha256 ")) for h in headers)
    if not signed and not required:
        return
    if not signed:
        raise SystemExit(f"commit {oid[:12]} exists but lacks required signature; stop, do not retry")
    try:
        git("verify-commit", oid)
    except SystemExit:
        raise SystemExit(f"commit {oid[:12]} exists; signature verification failed or unavailable; stop") from None
    print(f"verified signature {oid[:12]}", flush=True)


def execute(folder, batches, branch, head, remaining, guard, modules, pins):
    for i, (chosen, to_add, message) in enumerate(batches, 1):
        guard()
        msg = folder / f"message-{i}.txt"
        with msg.open("xb") as output:
            output.write(message)
        guard()
        if to_add:
            _, ref, base, current, current_links, _ = scan()
            if (ref, base, current, current_links) != (branch, head, remaining, modules):
                raise SystemExit("review changed before staging, scan again")
            paths = b"".join(n.encode() + b"\0" for n in sorted(to_add))
            git("add", "--pathspec-from-file=-", "--pathspec-file-nul", data=paths)
        actual = git("diff", "--cached", "--ignore-submodules=none", "--name-only", "--no-renames", "-z")
        if set(actual.decode().split("\0")[:-1]) != chosen:
            raise SystemExit("index scope mismatch")
        tree = git("write-tree").strip().decode()
        _, ref, base, current, current_links, _ = scan()
        if (ref, base) != (branch, head) or current.keys() != remaining.keys():
            raise SystemExit("HEAD or file list changed")
        for n, entry in remaining.items():
            if current[n][1] != entry[1] or (n not in to_add and current[n] != entry):
                raise SystemExit(f"changed during staging: {n}")
        expected_links = modules.copy()
        for name in chosen & pins.keys():
            target = pins[name]
            row = git("ls-tree", "-z", tree, "--", name)
            if not row.startswith(f"160000 commit {target}\t".encode()):
                raise SystemExit(f"gitlink tree mismatch: {name}")
            expected_links[name] = dict(modules[name], index=target)
        if current_links != expected_links:
            raise SystemExit("submodule changed during staging, inspect index")
        required = git("config", "--bool", "--default=false", "--get", "commit.gpgsign").strip() == b"true"
        guard()
        plain_path(msg, directory=False)
        git("commit", "-F", msg)
        oid, parent, saved = git("log", "-1", "--format=%H%x00%P%x00%T").decode().strip().split("\0")
        print(f"commit {oid[:12]} files={len(chosen)}", flush=True)
        if saved != tree or parent != ("" if head == "(initial)" else head):
            raise SystemExit("commit tree or parent differs, inspect HEAD")
        verify_signed_commit(oid, required)
        head = oid
        for n in chosen:
            xy, sha = remaining.pop(n)
            if xy[0] not in ".?" and xy[1] != ".":
                remaining[n] = ("." + xy[1], sha)
        _, ref, base, current, after_links, _ = scan()
        for name in chosen:
            modules.pop(name, None)
        if after_links != modules:
            raise SystemExit("submodule changed after commit, inspect HEAD and gitlinks")
        if (ref, base, current) != (branch, head, remaining):
            raise SystemExit("unexpected changes after commit, inspect HEAD and status")
    print(f"remaining={len(remaining)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all", action="store_true", help="show all rows")
    parser.add_argument("--link", action="append", default=[], metavar="ID=OID",
                        help="pin one selected gitlink to a full child commit ID; repeatable")
    parser.add_argument("--apply", metavar="KEY", help="confirmed review key, messages on stdin")
    parser.add_argument("groups", nargs="*", help="one comma-separated ID list per commit")
    args = parser.parse_args()
    root = Path(git("rev-parse", "--show-toplevel").decode().rstrip("\n"))
    if not root.is_absolute() or ".." in root.parts:
        raise SystemExit(f"unexpected Git worktree root: {root}")
    plain_path(root)
    os.chdir(root)
    relative = BACKUP_PARENT / f"commit-{secrets.token_hex(12)}"
    check_isolation(root, relative)
    key, branch, head, items, modules, children = scan()
    if not args.apply:
        if args.groups or args.link:
            parser.error("groups require --apply")
        print(f"{branch}@{head[:10]} files={len(items)} key={key}")
        show_modules(modules, children)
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
    if branch == "(detached)" and git("rev-parse", "--show-superproject-working-tree").strip():
        raise SystemExit("detached submodule HEAD: confirm a branch before committing")
    meta = Path(git("rev-parse", "--absolute-git-dir").decode().rstrip("\n"))
    markers = ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge",
               "rebase-apply", "sequencer", "index.lock")
    if any((meta / marker).exists() for marker in markers):
        raise SystemExit("Git operation in progress")
    batches = plan(args.groups, items)
    pins = confirm_links(args.link, batches, items, modules)
    check_isolation(root, relative, items, len(batches))
    for parent in (root / ISOLATION, root / BACKUP_PARENT):
        plain_path(parent, missing=True)
        parent.mkdir(exist_ok=True)
        plain_path(parent)
    check_isolation(root, relative, items, len(batches))
    folder = root / relative
    folder.mkdir(mode=0o700)  # Exclusive creation keeps other batches intact.
    try:
        identity = plain_path(folder)

        def require_folder():
            if plain_path(folder) != identity:
                raise SystemExit(f"backup directory changed: {folder}")

        def guard():
            require_folder()
            check_isolation(root, relative, items, len(batches))

        guard()
        backup(folder, head, items, require_folder, modules)
        guard()
        if scan()[0] != key:
            raise SystemExit("changed during backup, scan again")
        execute(folder, batches, branch, head, items.copy(), guard, modules.copy(), pins)
        require_folder()
        shutil.rmtree(folder)
    except BaseException:
        print(f"inspect HEAD and index, backup dir={folder}", file=sys.stderr)
        raise


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as exc:
        sys.exit(str(exc))
