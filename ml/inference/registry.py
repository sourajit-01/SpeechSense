"""Register verified local CTranslate2 bundles and atomically change the serving pointer."""
from __future__ import annotations

import argparse
from contextlib import closing
from datetime import datetime, timezone
from hashlib import file_digest
import json
from pathlib import Path
import re
import sqlite3

def connect(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=10)
    connection.execute("PRAGMA foreign_keys=ON")
    connection.executescript("""
      CREATE TABLE IF NOT EXISTS models(version TEXT PRIMARY KEY, path TEXT NOT NULL, hashes TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS history(id INTEGER PRIMARY KEY, version TEXT NOT NULL REFERENCES models(version),
                                         updated TEXT NOT NULL);
    """)
    return connection

def inventory(path: Path) -> dict[str, str]:
    mandatory = ["config.json", "model.bin", "tokenizer.json"]
    optional = ["vocabulary.json", "vocabulary.txt", "preprocessor_config.json"]
    if not path.is_dir() or any(not (path / name).is_file() for name in mandatory):
        raise ValueError("Register a local CTranslate2 directory containing config, weights, and tokenizer.")
    result = {}
    for name in mandatory + [name for name in optional if (path / name).is_file()]:
        with (path / name).open("rb") as handle:
            result[name] = file_digest(handle, "sha256").hexdigest()
    return result

def current(path: Path) -> tuple[str, str] | None:
    if not path.is_file():
        return None
    with closing(sqlite3.connect(path)) as connection:
        result = connection.execute("""
            SELECT path, version FROM models JOIN history USING (version) ORDER BY history.id DESC LIMIT 1
        """).fetchone()
    return result

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path("models/registry.sqlite"))
    sub = parser.add_subparsers(dest="command", required=True)
    register = sub.add_parser("register")
    register.add_argument("version")
    register.add_argument("path", type=Path)
    promote = sub.add_parser("promote")
    promote.add_argument("version")
    sub.add_parser("rollback")
    sub.add_parser("list")
    args = parser.parse_args()
    with connect(args.db) as registry:
        if args.command == "register":
            if not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", args.version):
                parser.error("Invalid version label.")
            model_path = args.path.resolve()
            registry.execute("INSERT INTO models VALUES(?,?,?)",
                             (args.version, str(model_path), json.dumps(inventory(model_path), sort_keys=True)))
            print("Registered " + args.version)
        elif args.command in ("promote", "rollback"):
            registry.execute("BEGIN IMMEDIATE")
            prior = registry.execute("SELECT version FROM history ORDER BY id DESC LIMIT 2").fetchall()
            version = args.version if args.command == "promote" else (prior[1][0] if len(prior) == 2 else None)
            file = registry.execute("SELECT path, hashes FROM models WHERE version=?", (version,)).fetchone()
            if not file:
                parser.error("No registered version is available for this operation.")
            if json.loads(file[1]) != inventory(Path(file[0])):
                parser.error("Registered model files have changed.")
            if not prior or prior[0][0] != version:
                registry.execute("INSERT INTO history(version,updated) VALUES(?,?)",
                                 (version, datetime.now(timezone.utc).isoformat()))
            print("Serving " + version)
        else:
            selected = current(args.db)
            print(json.dumps([{"version": v, "path": p, "active": selected == (p, v)}
                              for v, p in registry.execute("SELECT version,path FROM models ORDER BY rowid")], indent=2))

if __name__ == "__main__":
    main()

