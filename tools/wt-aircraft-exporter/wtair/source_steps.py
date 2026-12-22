"""Manifest-verified download and transactional raw model export."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

from .runtime import ROOT
from .wt_source import atomic_write, catalogue, digest, official_url, recover, relative_path, scoped_path, write_json

def load_profile(value):
    path = Path(value)
    raw = path.read_bytes()
    profile = json.loads(raw)
    if not isinstance(profile, dict) or profile.get("schema_version") != 1:
        raise ValueError("Expected aircraft profile schema_version 1")
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", profile["id"]):
        raise ValueError("Invalid aircraft profile ID")
    if not re.fullmatch(r"[a-z0-9_]+", profile["unit"]):
        raise ValueError("Invalid aircraft unit")
    source = profile["source"]
    if (not re.fullmatch(r"\d+(?:\.\d+){3}", source["version"])
            or not re.fullmatch(r"[a-f0-9]{64}", source["manifest_sha256"])):
        raise ValueError("Invalid source build or manifest pin")
    if not official_url(source["cdn"]).endswith("/"):
        raise ValueError("The CDN base URL must end in /")
    official_url(source["manifest_url"])
    if set(profile["models"]) != {"exterior", "cockpit"}:
        raise ValueError("The profile must declare exterior and cockpit")
    for model in profile["models"].values():
        if not re.fullmatch(r"[a-z0-9_]+", model["resource"]) or not isinstance(model["textures"], list):
            raise ValueError("Invalid model resource or texture list")
        for value in (model["pack"], model["descriptor"], *model["textures"]):
            relative_path(value)
    preview = profile.get("preview", {})
    if not isinstance(preview, dict) or not isinstance(preview.get("cockpit_keep_shared", []), list):
        raise ValueError("Expected preview settings and a list of shared cockpit groups")
    try:
        re.compile(preview.get("exterior_exclude", r"(?!)"))
    except re.error as exc:
        raise ValueError(f"Invalid exterior exclusion pattern: {exc}") from exc
    target = profile["target"]
    if (target["scope"] != "assets_only"
            or not re.fullmatch(r"/Game/WTImport/[A-Za-z][A-Za-z0-9_]*", target["namespace"])
            or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*_P", target["bundle"])):
        raise ValueError("Expected an assets_only target in /Game/WTImport")
    return profile, hashlib.sha256(raw).hexdigest()


def source_step(args, profile, profile_sha):
    source_root = scoped_path(args.work, "source")
    source_version = profile["source"]["version"]
    manifest = scoped_path(source_root, f"{source_version}.yup")
    data, rows = catalogue(profile, args.manifest, manifest)
    report = {
        "profile": profile["id"],
        "profile_sha256": profile_sha,
        "unit": profile["unit"],
        "version": source_version,
        "manifest_sha256": profile["source"]["manifest_sha256"],
        "bytes": sum(row["size"] for row in rows),
        "files": rows,
    }
    if args.command == "plan":
        print(json.dumps(report, indent=2))
        return
    source_root.mkdir(parents=True, exist_ok=True)
    recover(profile, rows, source_root, args.source_root)
    if not manifest.is_file():
        atomic_write(manifest, data)
    write_json(source_root / "recovery.json", report)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def run_tool(command, log, env=None, timeout=None):
    log.parent.mkdir(parents=True, exist_ok=True)
    print(f"Running {Path(command[0]).name}, log {log.name}", flush=True)
    with log.open("wb") as stream:
        proc = subprocess.run([str(part) for part in command], stdout=stream, stderr=subprocess.STDOUT, env=env, cwd=ROOT, timeout=timeout)
    if proc.returncode:
        lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
        errors = [line for line in lines if "Error:" in line or "Exception" in line]
        tail = "\n".join((errors or lines)[-12:])
        raise ValueError(f"Tool exited with {proc.returncode}. See {log}\n{tail}")


def tree_hashes(root):
    return {path.relative_to(root).as_posix(): digest(path)
            for path in sorted(root.rglob("*")) if path.is_file() and path != root / "receipt.json"}


def checked_receipt(directory, inputs):
    receipt = read_json(directory / "receipt.json")
    old = receipt["inputs"]
    # Versions 1.0.0 and 1.0.1 produced the same mesh output with eager Oodle loading.
    compatible_pairs = {
        ("f246adfa9cd97b24a790b4316600827c2e2bebf871778a795518a54a33aa8ed0",
         "7d239f9f619b73610ee9e33377e98ab8aca746d02952a41b2ba8a47f6dcd1c33"),
        ("bf90e6ca125aea436b24d4d3199388b4edc58941d5629ab4d708551cdf7e98fb",
         "420922f937e6751f1d8f5fb514c1b4083945e554c714c0db0a0f53850ccb0320"),
    }
    if (old.get("exporter"), old.get("decoder")) in compatible_pairs:
        old = {**old, **{k: inputs[k] for k in ("exporter", "decoder", "oodle_loader")}}
    if old != inputs or receipt["files"] != tree_hashes(directory):
        raise ValueError(f"Stale or modified outputs in {directory}. Use a fresh work directory.")
    return receipt


def export_step(args, profile, profile_sha):
    source = scoped_path(args.work, "source")
    recovery = read_json(source / "recovery.json")
    if recovery["profile_sha256"] != profile_sha:
        raise ValueError("Source receipt belongs to a different profile. Run fetch.")
    for row in recovery["files"]:
        if digest(scoped_path(source, row["path"])) != row["sha256"]:
            raise ValueError(f"Source hash changed: {row['path']}. Run fetch.")
    exports = scoped_path(args.work, "exports")
    exports.mkdir(exist_ok=True)
    decoder = ROOT / "wtair" / "wt_export.py"
    inputs = {"recovery": digest(source / "recovery.json"), "exporter": digest(decoder),
              'texture_contract': digest(decoder.with_name('texture_contract.py')),
              'decoder': digest(decoder.with_name('decoder.py')),
              'oodle_loader': digest(decoder.with_name('oodle.py'))}
    for kind, model in profile["models"].items():
        target = scoped_path(exports, kind)
        if target.exists():
            checked_receipt(target, inputs)
            print(f"Verified cached {kind} export")
            continue
        with TemporaryDirectory(dir=exports, prefix=f".{kind}-") as temp:
            temp = Path(temp)
            write_json(temp / "model.json", model)
            output = temp / "output"
            run_tool([sys.executable, "-B", "-m", "wtair.wt_export", temp / "model.json", source, output],
                     scoped_path(args.work, f"logs/export-{kind}.log"))
            info = read_json(output / "export.json")
            write_json(output / "receipt.json", {"inputs": inputs, "files": tree_hashes(output)})
            output.rename(target)
            print(f"{kind}: {info['faces']:,} source faces, {info['bones']} source nodes")
