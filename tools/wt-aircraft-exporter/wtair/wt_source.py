"""Read a pinned launcher catalogue and recover just the selected source files."""

import hashlib
from .yup import read_yup
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
from tempfile import NamedTemporaryFile
from urllib.parse import quote, urlsplit
from urllib.request import urlopen


def digest(path, algorithm="sha256"):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, algorithm).hexdigest()


def atomic_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temp = Path(stream.name)
            stream.write(data)
        temp.replace(path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def write_json(path, value):
    content = json.dumps(value, indent=2, ensure_ascii=True) + "\n"
    atomic_write(path, content.replace("\n", os.linesep).encode("utf-8"))


def relative_path(value):
    path = PurePosixPath(value)
    if path.is_absolute() or not path.parts or any(
        not re.fullmatch(r"[A-Za-z0-9_.-]+", part) or part in (".", "..")
        for part in path.parts
    ) or path.as_posix() != value:
        raise ValueError(f"Invalid profile path: {value!r}")
    return path


def scoped_path(root, relative):
    result = root / relative_path(relative)
    if not result.resolve().is_relative_to(root.resolve()):
        raise ValueError(f"Path escapes its work directory: {relative}")
    return result


def official_url(value):
    url = urlsplit(value)
    if (url.scheme != "https" or not url.hostname or url.netloc != url.hostname
            or not url.hostname.endswith((".gaijinent.com", ".gaijin.net"))
            or url.query or url.fragment):
        raise ValueError(f"Expected an official Gaijin HTTPS URL: {value}")
    return value


def catalogue(profile, manifest, destination, extra_files=()):
    source = profile["source"]
    expected = source["manifest_sha256"]
    if manifest is None:
        manifest = destination if destination.is_file() else None
    if manifest is not None:
        data = manifest.read_bytes()
    else:
        with urlopen(official_url(source["manifest_url"]), timeout=40) as response:
            official_url(response.url)
            data = response.read(32 * 1024 * 1024 + 1)
    if len(data) > 32 * 1024 * 1024 or hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("Launcher manifest SHA-256 mismatch")
    selected = {
        path for model in profile["models"].values()
        for path in (model["pack"], model["descriptor"], *model["textures"])
    }
    selected.update(relative_path(p).as_posix() for p in extra_files)
    found = {}
    for row in read_yup(data)[b"info"][b"files"]:
        name = "/".join(part.decode("utf-8") for part in row[b"path"])
        if name not in selected:
            continue
        sha = row[b"sha1"]
        sha = sha.hex() if len(sha) == 20 else sha.decode("ascii")
        if name in found or not re.fullmatch("[0-9a-f]{40}", sha) or row[b"length"] <= 0:
            raise ValueError(f"Invalid launcher record: {name}")
        found[name] = {"path": name, "size": row[b"length"], "manifest_sha1": sha}
    if missing := selected - found.keys():
        raise ValueError("Manifest does not contain: " + ", ".join(sorted(missing)))
    return data, sorted(found.values(), key=lambda row: row["path"])


def valid_file(path, row):
    return (path.is_file() and path.stat().st_size == row["size"]
            and digest(path, "sha1") == row["manifest_sha1"])


def recover(profile, rows, destination, local_roots):
    free = shutil.disk_usage(destination).free
    remaining = [row for row in rows if not valid_file(scoped_path(destination, row["path"]), row)]
    if sum(row["size"] for row in remaining) > free:
        raise ValueError("Insufficient space for manifest-pinned source files")
    cdn = official_url(profile["source"]["cdn"])
    for row in rows:
        name = row["path"]
        target = scoped_path(destination, name)
        if valid_file(target, row):
            print(f"Verified cached {name}", flush=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            local = next((p for root in local_roots
                          if valid_file(p := scoped_path(root, name), row)), None)
            with NamedTemporaryFile(dir=target.parent, suffix=".part", delete=False) as out:
                temp = Path(out.name)
            try:
                if local is not None:
                    shutil.copyfile(local, temp)
                else:
                    print(f"Fetching {name} ({row['size']:,} bytes)", flush=True)
                    with urlopen(cdn + quote(name), timeout=40) as response, temp.open("wb") as out:
                        official_url(response.url)
                        if response.status != 200:
                            raise ValueError(f"Unexpected download status for {name}: {response.status}")
                        remaining_bytes = row["size"]
                        while remaining_bytes:
                            block = response.read(min(4 * 1024 * 1024, remaining_bytes))
                            if not block:
                                raise ValueError(f"Truncated download: {name}")
                            out.write(block)
                            remaining_bytes -= len(block)
                        if response.read(1):
                            raise ValueError(f"Oversize download: {name}")
                if not valid_file(temp, row):
                    raise ValueError(f"Launcher SHA-1 mismatch: {name}")
                temp.replace(target)
            finally:
                temp.unlink(missing_ok=True)
            print(f"Verified {name}", flush=True)
        row["sha256"] = digest(target)
