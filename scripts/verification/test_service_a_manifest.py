"""Freeze hash and trusted-base regression tests."""
import importlib.util
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name('service_a_manifest.py')
spec = importlib.util.spec_from_file_location('service_a_manifest', SCRIPT)
assert spec and spec.loader
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        subprocess.run(['git', 'init', '-q', str(self.root)], check=True)
        for path, data in [('apps/service-a/app.ts', 'hello'), ('docs/api/service-b-contract.md', 'contract'), ('docs/api/service-b-v1.openapi.yaml', 'schema')]:
            target = self.root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(data)
        subprocess.run(['git', '-C', str(self.root), 'add', '.'], check=True)
        subprocess.run(['git', '-C', str(self.root), '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-qm', 'fixture'], check=True)
        self.commit = subprocess.check_output(['git', '-C', str(self.root), 'rev-parse', 'HEAD'], text=True).strip()
        self.template = {'status': 'phase-1-template', 'serviceRoot': 'apps/service-a', 'apiContractPaths': ['docs/api/service-b-contract.md', 'docs/api/service-b-v1.openapi.yaml'], 'allowedRuntimeConfigPaths': ['SERVICE_B_BASE_URL'], 'allowedServiceBOrigins': ['https://api.example.internal']}
        self.base = self.root / 'base.json'
        self.candidate = self.root / 'candidate.json'
        self.base.write_text(json.dumps(self.template))
        self.manifest = module.generate(self.root, self.template, self.commit, '2026-01-01T00:00:00Z')
        self.candidate.write_text(json.dumps(self.manifest))

    def check(self, bootstrap=True):
        module.verify(self.root, self.base, self.candidate, 'https://api.example.internal', bootstrap)

    def test_bootstrap_and_frozen_verification(self):
        self.check()
        self.base.write_text(json.dumps(self.manifest))
        self.check(False)

    def test_changed_added_and_removed_source_are_rejected(self):
        target = self.root / 'apps/service-a/app.ts'
        target.write_text('changed')
        with self.assertRaises(ValueError): self.check()
        target.write_text('hello')
        extra = self.root / 'apps/service-a/extra.ts'
        extra.write_text('new')
        with self.assertRaises(ValueError): self.check()
        extra.unlink()
        target.unlink()
        with self.assertRaises((ValueError, OSError)): self.check()

    def test_ignored_source_cannot_evade_freeze(self):
        (self.root / '.gitignore').write_text('apps/service-a/hidden.ts\n')
        (self.root / 'apps/service-a/hidden.ts').write_text('new')
        with self.assertRaises(ValueError): self.check()

    def test_each_contract_changed_is_rejected(self):
        for name in self.template['apiContractPaths']:
            target = self.root / name
            original = target.read_text()
            target.write_text('changed')
            with self.assertRaises(ValueError): self.check()
            target.write_text(original)

    def test_frozen_base_cannot_be_replaced_by_candidate(self):
        self.base.write_text(json.dumps(self.manifest))
        self.manifest['allowedServiceBOrigins'] = ['https://evil.example']
        self.candidate.write_text(json.dumps(self.manifest))
        with self.assertRaises(ValueError): self.check(False)

    def test_bootstrap_rejects_altered_allowlist_and_missing_base(self):
        self.manifest['allowedServiceBOrigins'] = ['https://evil.example']
        self.candidate.write_text(json.dumps(self.manifest))
        with self.assertRaises(ValueError): self.check()
        self.base.unlink()
        with self.assertRaises(OSError): self.check()

    def test_commit_must_exist_and_match_frozen_content(self):
        with self.assertRaises(ValueError): module.generate(self.root, self.template, 'a' * 40, '2026-01-01T00:00:00Z')
        self.manifest['freezeCommit'] = 'a' * 40
        self.candidate.write_text(json.dumps(self.manifest))
        with self.assertRaises(ValueError): self.check()
        (self.root / 'apps/service-a/app.ts').write_text('dirty')
        with self.assertRaises(ValueError): module.generate(self.root, self.template, self.commit, '2026-01-01T00:00:00Z')

    def test_template_without_bootstrap_rejected(self):
        with self.assertRaises(ValueError): self.check(False)
