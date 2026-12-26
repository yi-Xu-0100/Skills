#!/usr/bin/env python3
"""Local skill management for the DSH harness on this machine.

Subcommands:
    roots                      list scan roots with their precedence rank
    list                       list installed skills, flagging duplicates
    inspect NAME               detail for one skill
    validate NAME              check SKILL.md frontmatter
    install SOURCE             install a skill from a git URL or local directory

Python 3.12+. Reports local candidates, not the runtime registry.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

HOME = Path.home()
SKILL_FILE = "SKILL.md"
KEBAB = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
GIT_URL = re.compile(r"^(https?://|git@|ssh://|git://)", re.I)
# Known-but-ignored keys from other harnesses: worth a note, never an error.
FOREIGN_KEYS = {"allowed-tools", "license", "version", "model"}

import hashlib
import json

cwd = Path.cwd()
project = next((p for p in (cwd, *cwd.parents) if (p / ".git").exists()), cwd)


def managed_path(path):
    roots = [HOME / ".config/magpie/library/skills"]
    extra = os.getenv("SKILLS_MAGPIE_ROOT")
    if extra:
        root = Path(extra).expanduser()
        if not root.is_absolute():
            raise ValueError("SKILLS_MAGPIE_ROOT must be absolute")
        roots.append(root)
    return any(path.is_relative_to(root.resolve()) for root in roots)


ROOTS = [
    (100, "project-dsh", project / ".dsh/skills"),
    (200, "project-agents", project / ".agents/skills"),
    (400, "user-dsh", Path(os.getenv("DSH_HOME") or HOME / ".dsh") / "skills"),
    (500, "user-agents", Path(os.getenv("DSH_AGENTS_HOME") or HOME / ".agents") / "skills"),
]
FOREIGN_ROOT = HOME / ".claude" / "skills"  # cc-switch symlinks; not scanned by DSH

ROOT_ALIASES = {
    "project-dsh": ROOTS[0][2],
    "project-agents": ROOTS[1][2],
    "user-dsh": ROOTS[2][2],
    "user-agents": ROOTS[3][2],
    "dsh": ROOTS[2][2],
    "agents": ROOTS[3][2],
    "project": ROOTS[0][2],
    "user": ROOTS[2][2],
}


# --------------------------------------------------------------------------- #
# frontmatter
# --------------------------------------------------------------------------- #

def parse_frontmatter(text):
    """Use the installed DSH YAML parser. Never import code from the skill."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError("missing frontmatter")
    end = next((i for i, line in enumerate(lines[1:], 1) if line.rstrip() == "---"), None)
    if end is None:
        raise ValueError("missing closing ---")
    binary = os.getenv("DSH_NODE_EXECUTABLE")
    anchor = os.getenv("DSH_INSTALL_DIR")
    if not binary or not anchor:
        raise ValueError("need DSH_NODE_EXECUTABLE and DSH_INSTALL_DIR for YAML validation")
    js = """
    const fs = require("node:fs");
    const path = require("node:path");
    const yaml = require(path.join(process.env.DSH_INSTALL_DIR, "node_modules", "yaml"));
    const doc = yaml.parse(fs.readFileSync(0, "utf8"), {uniqueKeys:true, maxAliasCount:50});
    process.stdout.write(JSON.stringify(doc));
    """
    result = subprocess.run([binary, "-e", js], input="\n".join(lines[1:end]).encode(),
                            env=dict(os.environ, ELECTRON_RUN_AS_NODE="1"),
                            capture_output=True, timeout=15)
    if result.returncode:
        raise ValueError("invalid YAML or DSH parser unavailable")
    data = json.loads(result.stdout)
    if not isinstance(data, dict):
        raise ValueError("frontmatter must be a mapping")
    for key in ("name", "description"):
        if not isinstance(data.get(key), str) or not data[key].strip():
            raise ValueError(f"missing or invalid {key}")
    for key, default in (("disable-model-invocation", False), ("user-invocable", True)):
        value = str(data.get(key, default)).strip().lower()
        if value not in ("true", "yes", "on", "1", "false", "no", "off", "0"):
            raise ValueError(f"invalid {key}")
        data[key] = value in ("true", "yes", "on", "1")
    return data


from functools import lru_cache


@lru_cache(maxsize=256)
def parsed(text):
    return parse_frontmatter(text)


def read_skill_file(path):
    try:
        text = path.read_text(encoding="utf-8-sig")
        return parsed(text), len(text.splitlines()), None
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        return {}, 0, str(exc)


def policy(fields):
    if not fields:
        return "invalid"
    return ("manual" if fields["user-invocable"] else "hidden") if fields["disable-model-invocation"] else (
        "auto+manual" if fields["user-invocable"] else "auto-only")


def location(p):
    actual = p.resolve()
    label = "junction" if p.is_junction() else "symlink" if p.is_symlink() else "local"
    if managed_path(actual):
        label += "/Magpie"
    return f"{label} {actual}"


def local_name(p):
    return p.stem if p.is_file() else p.name


def check_skill(name: str, path: Path) -> tuple[list[str], list[str]]:
    """Return (errors, notes) for one skill directory."""
    fields, lines, err = read_skill_file(path)
    if err:
        return [err], []
    errors: list[str] = []
    notes: list[str] = []

    declared = fields.get("name", "")
    if not declared:
        errors.append("frontmatter is missing the required `name`")
    elif not KEBAB.match(declared):
        errors.append(f"`name: {declared}` is not kebab-case")
    elif declared != name:
        errors.append(f"`name: {declared}` does not match directory `{name}`")

    if not fields.get("description"):
        errors.append("frontmatter is missing the required `description`")

    foreign = sorted(set(fields) & FOREIGN_KEYS)
    if foreign:
        notes.append(f"keys DSH ignores (kept for other harnesses): {', '.join(foreign)}")
    if lines and lines < 8:
        notes.append(f"body is only {lines} lines; check nothing was truncated")
    return errors, notes


# --------------------------------------------------------------------------- #
# discovery
# --------------------------------------------------------------------------- #

FOREIGN_RANK = 900


def scan_roots(include_foreign: bool = False) -> list[tuple[int, str, Path, Path]]:
    """Return (rank, label, directory, SKILL.md path) for every found skill."""
    roots = list(ROOTS)
    if include_foreign:
        roots.append((FOREIGN_RANK, "claude-foreign", FOREIGN_ROOT))

    found: list[tuple[int, str, Path, Path]] = []
    for rank, label, root in roots:
        if not root.is_dir():
            continue
        for entry in sorted(root.iterdir(), key=lambda p: p.name.lower()):
            if entry.name.startswith("."):
                continue
            if entry.is_dir():
                skill_md = entry / SKILL_FILE
                if skill_md.is_file():
                    found.append((rank, label, entry, skill_md))
            elif entry.suffix.lower() == ".md":
                found.append((rank, label, entry, entry))
    return found


def find_one(name: str, include_foreign: bool = True) -> list[tuple[int, str, Path, Path]]:
    return [h for h in scan_roots(include_foreign)
            if name in (local_name(h[2]), read_skill_file(h[3])[0].get("name"))]


# --------------------------------------------------------------------------- #
# commands
# --------------------------------------------------------------------------- #

def cmd_roots(args: argparse.Namespace) -> int:
    print("Local default roots only. Check preset, scope and runtime providers separately.")
    for rank, label, root in ROOTS:
        mark = "ok " if root.is_dir() else "-- "
        print(f"  [{mark}] rank {rank:<4} {label:<15} {root}")
    print(f"\nNot scanned by DSH, but shared with other harnesses:\n  {FOREIGN_ROOT}")
    print("\nDiscovery depth is 1: only <root>/<name>/SKILL.md and <root>/<name>.md.")
    return 0


def cmd_list(args):
    print("Filesystem candidates only; confirm the winner in the active DSH session.")
    seen = set()
    failed = False
    for rank, label, entry, md in scan_roots(args.all):
        fields, _, err = read_skill_file(md)
        name = fields.get("name", local_name(entry))
        print(name, rank, label, policy(fields), location(entry))
        if rank != FOREIGN_RANK and name in seen:
            print("  duplicate candidate:", name)
        seen.add(name)
        errors, notes = check_skill(local_name(entry), md)
        for issue in errors:
            print("  ERROR:", issue)
        failed |= bool(errors)
        if args.command != "list":
            for note in notes:
                print("  note:", note)
    return int(failed)


def cmd_inspect(args: argparse.Namespace) -> int:
    hits = find_one(args.name)
    if not hits:
        print(f"skill `{args.name}` not found in any scanned root", file=sys.stderr)
        return 1

    for rank, label, directory, skill_md in sorted(hits):
        fields, lines, err = read_skill_file(skill_md)
        print(f"name      : {args.name}")
        print(f"root      : {label} (rank {rank})")
        print(f"path      : {directory}")
        print(f"skill file: {skill_md.name} ({lines} lines)")
        print(f"declared  : name={fields.get('name', '<missing>')}")
        print(f"description: {fields.get('description', '<missing>')}")
        print("policy    :", policy(fields))
        print("location  :", location(directory))
        errors, notes = check_skill(local_name(directory), skill_md)
        for note in notes:
            print(f"note      : {note}")
        for problem in errors:
            print(f"ERROR     : {problem}")

        files = sorted(p.relative_to(directory).as_posix()
                       for p in directory.rglob("*") if p.is_file())
        print(f"files ({len(files)}): {', '.join(files[:12])}"
              + (" ..." if len(files) > 12 else ""))
        if len(hits) > 1:
            print("WARNING   : multiple candidates; verify runtime provider and scope")
        print()
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    hits = find_one(args.name)
    if not hits:
        print(f"skill `{args.name}` not found in any scanned root", file=sys.stderr)
        return 1

    failed = False
    for _, label, directory, skill_md in sorted(hits):
        errors, notes = check_skill(local_name(directory), skill_md)
        for note in notes:
            print(f"note  [{label}] {note}")
        for problem in errors:
            print(f"ERROR [{label}] {problem}")
            failed = True
        if not errors:
            print(f"OK    [{label}] {directory}")
    return 1 if failed else 0


def resolve_root(value: str) -> Path:
    if value in ROOT_ALIASES:
        return ROOT_ALIASES[value]
    return Path(value).expanduser()


def snapshot(folder):
    result = {}
    if folder.resolve() != folder or not folder.is_dir():
        raise ValueError("linked or missing directory")
    for p in folder.rglob("*"):
        if p.is_symlink() or p.is_junction():
            raise ValueError("nested links not supported")
        if p.is_file():
            with p.open("rb") as stream:
                result[p.relative_to(folder)] = hashlib.file_digest(stream, "sha256").digest()
    return result


def previous(target, force):
    if target.resolve() != target or target.is_junction() or target.is_symlink():
        raise ValueError("linked target: update the managed source instead")
    if managed_path(target):
        raise ValueError("use Magpie Library to update managed skills")
    if os.path.lexists(target.with_suffix(".md")):
        raise ValueError("flat skill with same name exists")
    if not target.exists():
        return None
    if not force or not (target / SKILL_FILE).is_file():
        raise ValueError("existing target requires --force and a skill entry")
    return snapshot(target)


def validate_bundle(name, folder):
    errors, _ = check_skill(name, folder / SKILL_FILE)
    if errors:
        raise ValueError("; ".join(errors))


def publish(stage, target, old, expected):
    if previous(target, old is not None) != old:
        raise ValueError("destination changed during staging")
    backup = None
    if old is not None:
        backup = Path(tempfile.mkdtemp(prefix=".previous-", dir=target.parent)) / target.name
        target.rename(backup)
        print("backup:", backup, flush=True)
    installed = False
    try:
        if backup and snapshot(backup) != old:
            raise ValueError("backup mismatch")
        stage.rename(target)
        installed = True
        if snapshot(target) != expected:
            raise ValueError("installed bytes differ")
    except BaseException:
        if installed:
            failed = Path(tempfile.mkdtemp(prefix=".failed-", dir=target.parent))
            target.rename(failed / target.name)
        if backup and not os.path.lexists(target):
            backup.rename(target)
            print("restored:", target)
        raise


def check_source(source):
    """Reject URL userinfo and signed links before invoking Git."""
    if any(c in source for c in "?#\r\n") or "\\" in source:
        raise ValueError("use a clean Git URL without credentials, query or fragment")
    if source.lower().startswith("git@"):
        if not re.fullmatch(r"git@[^@:/\s]+:.+", source):
            raise ValueError("invalid Git SSH source")
        return
    try:
        url = urlsplit(source)
        if url.hostname and url.password is None and (
            url.username is None or (url.scheme == "ssh" and url.username == "git")
        ):
            return
    except ValueError:
        pass
    raise ValueError("use a clean Git URL without credentials, query or fragment")


def check_package(paths):
    """A local copy includes ignored files, unlike a Git checkout."""
    for path in paths:
        name = path.name.lower()
        if (name == ".env" or (name.startswith(".env.") and name != ".env.example")
                or name.endswith((".local.json", ".pem", ".p12", ".pfx", ".key"))
                or name in {"id_rsa", "id_ed25519", ".netrc", ".npmrc"}):
            raise ValueError("private file in skill package; move it outside the source")


def cmd_install(args):
    root = resolve_root(args.root)
    if not root.is_absolute() or root.resolve() != root:
        raise ValueError("use an absolute, unlinked root or a known alias")
    remote = GIT_URL.match(args.source)
    if remote:
        check_source(args.source)
    name = args.name or Path(args.source.rstrip("/")).name.removesuffix(".git")
    if not KEBAB.fullmatch(name) or Path(name).is_reserved():
        raise ValueError("invalid skill name")
    target = root / name
    old = previous(target, args.force)
    if not remote:
        source = Path(args.source).expanduser().absolute()
        if source.is_symlink() or source.is_junction():
            raise ValueError("linked or missing directory")
        source = source.resolve(strict=True)
        if target.is_relative_to(source) or source.is_relative_to(target):
            raise ValueError("source and destination overlap")
        check_package(snapshot(source))
        validate_bundle(name, source)
    if args.dry_run:
        print("would install:", target, "(remote not fetched)" if remote else "(local checked)")
        return 0
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".install-", dir=root) as tmp:
        stage = Path(tmp) / name
        if remote:
            source = Path(tmp) / "checkout-src"
            if stage == source:
                source = Path(tmp) / "checkout-alt"
            subprocess.run(["git", "clone", "--depth", "1",
                            "--", args.source, source], check=True, capture_output=True, timeout=120)
        original = snapshot(source)
        check_package(original)
        if not args.keep_git:
            original = {k: v for k, v in original.items() if ".git" not in k.parts}
        ignore = None if args.keep_git else shutil.ignore_patterns(".git")
        shutil.copytree(source, stage, ignore=ignore)
        if snapshot(stage) != original:
            raise ValueError("copy mismatch")
        validate_bundle(name, stage)
        publish(stage, target, old, original)
    print("installed:", target, "(verify in DSH)")
    return 0


# cli
# --------------------------------------------------------------------------- #

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dsh_skill",
        description="Manage DSH skills in the local scan roots.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("roots", help="list scan roots and precedence").set_defaults(func=cmd_roots)

    p_list = sub.add_parser("list", help="list installed skills")
    p_list.add_argument("--all", action="store_true",
                        help="also show the foreign ~/.claude/skills root")
    p_list.set_defaults(func=cmd_list)
    audit = sub.add_parser("audit", aliases=["doctor"], help="audit local candidates")
    audit.add_argument("--all", action="store_true")
    audit.set_defaults(func=cmd_list)

    p_inspect = sub.add_parser("inspect", help="detail for one skill")
    p_inspect.add_argument("name")
    p_inspect.set_defaults(func=cmd_inspect)

    p_validate = sub.add_parser("validate", help="check SKILL.md frontmatter")
    p_validate.add_argument("name")
    p_validate.set_defaults(func=cmd_validate)

    p_install = sub.add_parser("install", help="install from a git URL or local directory")
    p_install.add_argument("source")
    p_install.add_argument("--name", help="skill directory name (default: derived)")
    p_install.add_argument("--root", default="user-dsh",
                           help="target root alias or absolute path (default: user-dsh)")
    p_install.add_argument("--force", action="store_true", help="replace an existing skill")
    p_install.add_argument("--keep-git", action="store_true",
                           help="keep .git so the skill can be updated with git pull")
    p_install.add_argument("--dry-run", action="store_true", help="report without writing")
    p_install.set_defaults(func=cmd_install)
    return parser


def main(argv: list[str] | None = None) -> int:
    # Descriptions are Chinese; the default Windows console codepage mangles them.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError):
            pass

    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except subprocess.SubprocessError:
        print("external process failed or timed out", file=sys.stderr)
        return 1
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
