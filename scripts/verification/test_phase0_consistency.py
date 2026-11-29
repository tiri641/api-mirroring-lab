"""Mutation regressions for the Phase 0 cross-document checker."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import shutil
import tempfile
import unittest
from pathlib import Path


REPOSITORY = Path(__file__).resolve().parents[2]
CHECKER_PATH = REPOSITORY / "scripts/verification/phase0-consistency.py"
SPEC = importlib.util.spec_from_file_location("phase0_consistency", CHECKER_PATH)
assert SPEC and SPEC.loader
CHECKER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CHECKER)


class Phase0ConsistencyMutationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="phase0-consistency-")
        self.root = Path(self.temp.name) / "repo"
        shutil.copytree(
            REPOSITORY,
            self.root,
            ignore=shutil.ignore_patterns(".git", "__pycache__", ".venv", "node_modules"),
        )
        self.old_root = CHECKER.ROOT
        CHECKER.ROOT = self.root

    def tearDown(self) -> None:
        CHECKER.ROOT = self.old_root
        self.temp.cleanup()

    def mutate_once(self, relative_path: str, old: str, new: str) -> None:
        path = self.root / relative_path
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text, f"fixture text not found in {relative_path}: {old}")
        path.write_text(text.replace(old, new, 1), encoding="utf-8")

    def run_checker(self) -> tuple[int, str]:
        CHECKER.ERRORS.clear()
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            result = CHECKER.main()
        return result, output.getvalue()

    def assert_mutation_rejected(self, relative_path: str, old: str, new: str, message: str) -> None:
        baseline_code, baseline_output = self.run_checker()
        self.assertEqual(baseline_code, 0, f"mutation test requires a green baseline:\n{baseline_output}")
        self.mutate_once(relative_path, old, new)
        code, output = self.run_checker()
        self.assertNotEqual(code, 0, output)
        self.assertIn(message, output)

    def test_unmodified_snapshot_passes(self) -> None:
        code, output = self.run_checker()
        self.assertEqual(code, 0, output)

    def test_malformed_acceptance_id_is_rejected(self) -> None:
        self.assert_mutation_rejected(
            "docs/testing/acceptance-tests.md",
            "| TC-001 |",
            "| TC-0010 |",
            "malformed TC ID",
        )

    def test_malformed_requirement_id_is_rejected(self) -> None:
        self.assert_mutation_rejected(
            "docs/requirements/requirements.md",
            "| FR-006 |",
            "| FR-0380 |",
            "malformed requirement ID",
        )

    def test_retry_attempt_limit_is_compared_as_a_number(self) -> None:
        self.assert_mutation_rejected(
            "docs/testing/test-case-records.md",
            "論理request全体でUAT HTTPは最大4回",
            "論理request全体でUAT HTTPは最大14回",
            "TC-009/TC-010 cumulative HTTP attempt limit must equal 4",
        )

    def test_failure_message_budget_includes_failure_metadata(self) -> None:
        self.assert_mutation_rejected(
            "docs/design/sqs-message.md",
            "元masked envelope（bodyと引き継ぐ全属性の合計）は332 KiB以下",
            "元masked envelope（bodyと引き継ぐ全属性の合計）は340 KiB以下",
            "SQS payload source is missing required contract",
        )

    def test_manual_replay_budget_is_persisted_and_bounded(self) -> None:
        self.assert_mutation_rejected(
            "docs/design/sqs-message.md",
            "manualReplayAttemptsConsumed < 3",
            "manualReplayAttemptsConsumed < 30",
            "manualReplayAttemptsConsumed must remain a persistent maximum of 3",
        )

    def test_invariant_registry_entry_cannot_be_dropped(self) -> None:
        self.assert_mutation_rejected(
            "docs/reviews/phase-0-consistency-matrix.md",
            "| INV-RETRY-BUDGET |",
            "| INV-RETRY-BUDGET-REMOVED |",
            "invariant registry must include INV-RETRY-BUDGET",
        )

    def test_replay_acceptance_covers_quiescence_and_target_version(self) -> None:
        self.assert_mutation_rejected(
            "docs/testing/test-case-records.md",
            "ESM Disabled・Lambda② executions=0・in-flight=0・target sequence/UAT version一致",
            "ESM Enabled・Lambda② executions=1・in-flight=1・target sequence/UAT version不一致",
            "TC-029 replay gates is missing required contract",
        )

    def test_prod_latency_contributions_are_both_measured(self) -> None:
        self.assert_mutation_rejected(
            "docs/testing/acceptance-tests.md",
            "同期Prod HTTP転送時間とSQS enqueue待ち時間",
            "同期Prod HTTP転送時間",
            "TC-004 performance acceptance is missing required contract",
        )

    def test_migration_record_has_auth_and_mirror_pause_timestamps(self) -> None:
        self.assert_mutation_rejected(
            "docs/testing/test-case-records.md",
            "auth成功結果、mirror停止/再開時刻、停止継続時間",
            "auth成功結果",
            "TC-021 migration record is missing required contract",
        )

    def test_payload_boundaries_cover_metadata_and_path_headers(self) -> None:
        self.assert_mutation_rejected(
            "docs/testing/test-case-records.md",
            "path+query 10 KiB/10 KiB+1、headers 8 KiB/8 KiB+1",
            "path+query 10 KiB/10 KiB+1",
            "TC-037 proxy boundaries is missing required contract",
        )

    def test_payload_guard_rejects_before_relay_or_prod(self) -> None:
        self.assert_mutation_rejected(
            "docs/testing/test-case-records.md",
            "Lambda① invokeとProd HTTPが0回",
            "Lambda① invokeとProd HTTPが1回",
            "TC-037 record authorizer isolation is missing required contract",
        )

    def test_payload_guard_stays_outside_vpc(self) -> None:
        self.assert_mutation_rejected(
            "docs/design/network-dns-tls.md",
            "Lambda⑥ Payload GuardはVPC外",
            "Lambda⑥ Payload GuardはVPC内",
            "payload authorizer network is missing required contract",
        )

    def test_freeze_manifest_requires_exact_origin_allowlist(self) -> None:
        self.assert_mutation_rejected(
            "docs/testing/service-a-freeze.template.json",
            '"https://api.example.internal"',
            '"https://*.example.internal"',
            "freeze manifest origins must be exact HTTPS origins",
        )

    def test_secret_scan_freeze_does_not_allow_auth_secret_arn(self) -> None:
        self.assert_mutation_rejected(
            "docs/testing/service-a-freeze.template.json",
            '"allowedRuntimeConfigPaths": [\n    "SERVICE_B_BASE_URL"\n  ]',
            '"allowedRuntimeConfigPaths": [\n    "SERVICE_B_BASE_URL",\n    "SERVICE_B_AUTH_SECRET_ARN"\n  ]',
            "Service A freeze exceptions must not allow changing the authentication Secret ARN",
        )

    def test_review_freeze_procedure_is_machine_checked(self) -> None:
        self.assert_mutation_rejected(
            ".github/agents/README.md",
            "レビュー開始後はworktreeを変更しない",
            "レビュー開始後はworktreeを編集できる",
            "review freeze procedure missing",
        )

    def test_encryption_cost_modes_stay_aligned(self) -> None:
        self.assert_mutation_rejected(
            "docs/cost/estimate.md",
            "SQS/DLQは`SSE-SQS`",
            "SQS/DLQは`SSE-KMS`",
            "cost encryption contract is missing: `SSE-SQS`",
        )


if __name__ == "__main__":
    unittest.main()
