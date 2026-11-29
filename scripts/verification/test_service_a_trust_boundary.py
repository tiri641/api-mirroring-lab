"""Regression checks for the local trusted-base verifier; not GitHub enforcement."""
import importlib.util
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name('service_a_manifest.py')
spec = importlib.util.spec_from_file_location('freeze_trust_test', SCRIPT)
assert spec and spec.loader
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class TrustedBaseTests(unittest.TestCase):
    def test_initial_freeze_uses_main_template_and_candidate_bootstrap_validator(self):
        workflow = (SCRIPT.parents[2] / '.github/workflows/phase-1.yml').read_text()
        self.assertIn('git show origin/main:docs/testing/service-a-freeze.template.json', workflow)
        self.assertIn('bootstrap=(--bootstrap)', workflow)
        self.assertIn('git show origin/main:docs/testing/service-a-freeze.json', workflow)
        self.assertIn('git show origin/main:scripts/verification/service_a_manifest.py', workflow)

    def test_missing_or_template_base_fails_without_bootstrap(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            base = root / 'base.json'
            candidate = root / 'candidate.json'
            candidate.write_text('{}')
            with self.assertRaises(OSError):
                module.verify(root, base, candidate, 'https://api.example.internal')
            template = {'status': 'phase-1-template', 'serviceRoot': 'apps/service-a',
                        'apiContractPaths': module.CONTRACTS,
                        'allowedRuntimeConfigPaths': ['SERVICE_B_BASE_URL'],
                        'allowedServiceBOrigins': ['https://api.example.internal']}
            base.write_text(json.dumps(template))
            candidate.write_text(json.dumps(template))
            with self.assertRaises(ValueError):
                module.verify(root, base, candidate, 'https://api.example.internal')

    def test_protected_checker_rejects_candidate_manifest_and_source_change(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            subprocess.run(['git', 'init', '-q', str(root)], check=True)
            for name in [module.ROOT + '/app.ts', *module.CONTRACTS]:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('original')
            subprocess.run(['git', '-C', str(root), 'add', '.'], check=True)
            subprocess.run(['git', '-C', str(root), '-c', 'user.name=Test', '-c',
                            'user.email=test@example.invalid', 'commit', '-qm', 'fixture'], check=True)
            commit = subprocess.check_output(['git', '-C', str(root), 'rev-parse', 'HEAD'], text=True).strip()
            template = {'serviceRoot': module.ROOT, 'apiContractPaths': module.CONTRACTS,
                        'allowedRuntimeConfigPaths': ['SERVICE_B_BASE_URL'],
                        'allowedServiceBOrigins': ['https://api.example.internal']}
            manifest = module.generate(root, template, commit, '2026-01-01T00:00:00Z')
            base, candidate = root / 'base.json', root / 'candidate.json'
            base.write_text(json.dumps(manifest))
            candidate.write_text(json.dumps(manifest))
            module.verify(root, base, candidate, 'https://api.example.internal')
            (root / module.ROOT / 'app.ts').write_text('modified')
            manifest['allowedServiceBOrigins'] = ['https://other.example']
            candidate.write_text(json.dumps(manifest))
            with self.assertRaises(ValueError):
                module.verify(root, base, candidate, 'https://api.example.internal')


if __name__ == '__main__':
    unittest.main()
