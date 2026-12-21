"""Refresh the War Thunder aircraft index from Gaijin's production launcher."""
import hashlib
import json
from pathlib import Path
import re
from urllib.request import urlopen

from .aircraft_catalog import refresh
from .wt_source import atomic_write, digest, official_url, write_json
from .yup import read_yup

PRODUCTION = 'https://yupmaster.gaijinent.com/yuitem/get_version_yup.php?proj=warthunder&tag='
CDN = 'https://04-warthunder-cdnnow-s3.cdn.gaijin.net/warthunder/'
MAX_MANIFEST = 32 * 1024 * 1024


def download(url, max_bytes):
    with urlopen(url, timeout=25) as response:
        if response.url != PRODUCTION:
            official_url(response.url)
        data = response.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError('Launcher response exceeds its size limit')
    return data


def production_manifest():
    urls = download(PRODUCTION, 64 * 1024).decode('ascii').splitlines()
    failures = []
    for url in urls:
        match = re.fullmatch(r'https://[a-z0-9.-]+/([0-9a-f]{40})\.yup', url)
        if not match:
            continue
        try:
            raw = download(official_url(url), MAX_MANIFEST)
            if hashlib.sha1(raw).hexdigest() != match[1]:
                raise ValueError('Manifest SHA-1 does not match its distribution filename')
            manifest = read_yup(raw)
            version = manifest[b'info'][b'version'].decode('ascii')
            directory = manifest[b'info'][b'name'].decode('ascii')
            if (manifest[b'yup'][b'project'] != b'warthunder'
                    or manifest[b'yup'][b'version'] != version.encode('ascii')
                    or not re.fullmatch(r'\d+(?:\.\d+){3}', version)
                    or not re.fullmatch(r'[a-f0-9]{40}', directory)):
                raise ValueError('Unrecognized War Thunder production manifest')
            return dict(version=version, manifest_url=url,
                        manifest_sha256=hashlib.sha256(raw).hexdigest(),
                        cdn=f'{CDN}{version}/{directory}/'), raw
        except (OSError, ValueError, KeyError, TypeError) as exc:
            failures.append(str(exc))
    errors = '; '.join(dict.fromkeys(failures))
    raise ValueError('Could not read a verified production manifest' + (f' ({errors})' if errors else ''))


def active_catalogue(root):
    current = root/'current.json'
    if not current.is_file():
        return root
    pointer = json.loads(current.read_bytes())
    name = pointer['release']
    if not re.fullmatch(r'\d+(?:\.\d+){3}-[a-f0-9]{12}', name):
        raise ValueError('Invalid release in the aircraft catalogue pointer')
    release = root/'releases'/name
    if digest(release/'catalog.json') != pointer['sha256']:
        raise ValueError('Active aircraft catalogue changed after verification')
    return release


def catalogue_for_profile(root, profile):
    """Select matching metadata caches without changing the project's source pin."""
    pin = profile['source']
    path = root/'releases'/f"{pin['version']}-{pin['manifest_sha256'][:12]}"
    for candidate in (path, root):
        index = candidate/'catalog.json'
        if index.is_file() and json.loads(index.read_bytes())['source']['manifest_sha256'] == pin['manifest_sha256']:
            return candidate
    return root


def update(root, local_roots=(), progress=print):
    root = root.resolve()
    progress('Checking the War Thunder production launcher manifest')
    source, raw = production_manifest()
    name = f"{source['version']}-{source['manifest_sha256'][:12]}"
    release = root/'releases'/name
    manifest = release/'source'/f"{source['version']}.yup"
    if not manifest.exists():
        atomic_write(manifest, raw)
    caches = (root/'source', *local_roots)
    result = refresh(release, {'source': source}, caches, progress)
    if not result['aircraft'] or any(not header['models'] for header in result['headers']):
        raise ValueError('Updated resource index has no matching aircraft or cockpit inventory')
    write_json(root/'current.json', dict(release=name, sha256=digest(release/'catalog.json')))
    return result
