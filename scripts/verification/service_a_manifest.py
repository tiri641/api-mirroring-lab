"""Create and check a frozen Service A snapshot against a protected base manifest."""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

_ENDPOINT_PATH = Path(__file__).with_name('service_a_freeze.py')
_spec = importlib.util.spec_from_file_location('trusted_endpoint_validator', _ENDPOINT_PATH)
assert _spec and _spec.loader
_endpoint = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_endpoint)

ROOT = 'apps/service-a'
CONTRACTS = ['docs/api/service-b-contract.md', 'docs/api/service-b-v1.openapi.yaml']
POLICY_KEYS = ('serviceRoot', 'apiContractPaths', 'allowedRuntimeConfigPaths', 'allowedServiceBOrigins')


def source_hashes(root: Path) -> dict[str, str]:
    result = subprocess.run(['git', '-C', str(root), 'ls-files', '-z', '--cached', '--others', '--exclude-standard', '--', ROOT], check=True, capture_output=True)
    names = set(result.stdout.decode('utf-8').split('\0')) - {''}
    source_root = root / ROOT
    if source_root.is_symlink() or not source_root.is_dir():
        raise ValueError('Service A source directory missing or invalid')
    for directory, dirs, files in os.walk(source_root, followlinks=False):
        for entry in dirs:
            if (Path(directory) / entry).is_symlink():
                raise ValueError('source symlink directory forbidden')
        dirs[:] = [entry for entry in dirs if entry not in ('node_modules', '.next')]
        for entry in files:
            if entry.startswith('.env') or entry.endswith('.tsbuildinfo'):
                continue
            names.add((Path(directory) / entry).relative_to(root).as_posix())
    names = sorted(names)
    if not names:
        raise ValueError('Service A source files are missing')
    hashes = {}
    for name in names:
        path = root / name
        if not name.startswith(ROOT + '/') or path.is_symlink() or not path.is_file():
            raise ValueError('source file missing or invalid')
        hashes[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return hashes


def contract_digest(root: Path) -> str:
    digest = hashlib.sha256()
    for name in sorted(CONTRACTS):
        path = root / name
        if path.is_symlink() or not path.is_file():
            raise ValueError('contract file missing or invalid')
        digest.update(name.encode('utf-8') + b'\0' + path.read_bytes() + b'\0')
    return digest.hexdigest()


def validate_policy(manifest: dict) -> None:
    if manifest.get('serviceRoot') != ROOT or manifest.get('apiContractPaths') != CONTRACTS or manifest.get('allowedRuntimeConfigPaths') != ['SERVICE_B_BASE_URL']:
        raise ValueError('invalid freeze policy')
    origins = manifest.get('allowedServiceBOrigins')
    if not isinstance(origins, list) or not origins:
        raise ValueError('origin list missing')
    for origin in origins:
        _endpoint.validate_endpoint(origin, origins)


def validate_commit(root: Path, commit: str) -> None:
    if not re.fullmatch(r'[0-9a-f]{40}', commit):
        raise ValueError('freeze commit must be a full Git SHA')
    try:
        actual = subprocess.check_output(['git', '-C', str(root), 'rev-parse', '--verify', commit + '^{commit}'], stderr=subprocess.DEVNULL, text=True).strip()
        tree = subprocess.check_output(['git', '-C', str(root), 'ls-tree', '-r', '-z', commit, '--', ROOT, *CONTRACTS])
        if actual != commit:
            raise ValueError('invalid freeze commit')
        files = {}
        for entry in filter(None, tree.split(b'\0')):
            metadata, raw_name = entry.split(b'\t', 1)
            mode, kind, blob = metadata.decode('ascii').split(' ')
            if mode not in ('100644', '100755') or kind != 'blob':
                raise ValueError('freeze tree contains nonregular file')
            files[raw_name.decode('utf-8')] = subprocess.check_output(['git', '-C', str(root), 'cat-file', 'blob', blob])
        committed_sources = {name: hashlib.sha256(data).hexdigest() for name, data in files.items() if name.startswith(ROOT + '/')}
        if committed_sources != source_hashes(root):
            raise ValueError('source differs from freeze commit')
        for name in CONTRACTS:
            if name not in files or files[name] != (root / name).read_bytes():
                raise ValueError('contract differs from freeze commit')
    except (subprocess.CalledProcessError, UnicodeError) as error:
        raise ValueError('freeze commit unavailable') from error


def generate(root: Path, template: dict, commit: str, timestamp: str) -> dict:
    validate_policy(template)
    validate_commit(root, commit)
    return {'status': 'frozen', **{key: template[key] for key in POLICY_KEYS}, 'freezeCommit': commit,
            'generatedAt': timestamp, 'files': source_hashes(root), 'apiContractDigest': contract_digest(root)}


def verify(root: Path, trusted_path: Path, candidate_path: Path, endpoint: str, bootstrap: bool = False) -> None:
    trusted = json.loads(trusted_path.read_text(encoding='utf-8'))
    candidate = json.loads(candidate_path.read_text(encoding='utf-8'))
    if not isinstance(trusted, dict) or not isinstance(candidate, dict):
        raise ValueError('manifest must be an object')
    validate_policy(trusted)
    validate_policy(candidate)
    _endpoint.validate_manifest_endpoint(trusted_path, endpoint)
    if trusted.get('status') == 'frozen':
        if candidate != trusted:
            raise ValueError('candidate differs from protected base manifest')
    elif trusted.get('status') == 'phase-1-template' and bootstrap:
        if any(trusted.get(key) != candidate.get(key) for key in POLICY_KEYS):
            raise ValueError('candidate policy differs from protected base template')
    else:
        raise ValueError('protected frozen manifest unavailable')
    if candidate.get('status') != 'frozen' or not re.fullmatch(r'[0-9a-f]{40}', str(candidate.get('freezeCommit', ''))):
        raise ValueError('candidate is not frozen')
    if candidate.get('files') != source_hashes(root) or candidate.get('apiContractDigest') != contract_digest(root):
        raise ValueError('source or contract differs from frozen manifest')
    validate_commit(root, candidate['freezeCommit'])


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest='command', required=True)
    gen = sub.add_parser('generate')
    gen.add_argument('--root', type=Path, required=True)
    gen.add_argument('--template', type=Path, required=True)
    gen.add_argument('--commit', required=True)
    gen.add_argument('--output', type=Path, required=True)
    check = sub.add_parser('verify')
    check.add_argument('--root', type=Path, required=True)
    check.add_argument('--trusted-manifest', type=Path, required=True)
    check.add_argument('--candidate-manifest', type=Path, required=True)
    check.add_argument('--endpoint', required=True)
    check.add_argument('--bootstrap', action='store_true')
    args = parser.parse_args()
    try:
        if args.command == 'generate':
            template = json.loads(args.template.read_text(encoding='utf-8'))
            manifest = generate(args.root, template, args.commit, datetime.now(timezone.utc).isoformat())
            args.output.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        else:
            verify(args.root, args.trusted_manifest, args.candidate_manifest, args.endpoint, args.bootstrap)
    except (OSError, ValueError, json.JSONDecodeError, subprocess.CalledProcessError) as error:
        print(f'Service A freeze check failed: {error}', file=sys.stderr)
        return 1
    print('Service A freeze operation succeeded.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
