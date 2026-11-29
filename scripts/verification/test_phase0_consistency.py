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
        self.addCleanup(setattr, CHECKER, "ROOT", self.old_root)
        self.addCleanup(self.temp.cleanup)
        baseline_code, baseline_output = self.run_checker()
        self.assertEqual(baseline_code, 0, f"mutation test requires a green baseline:\n{baseline_output}")

    def mutate_once(self, relative_path: str, old: str, new: str) -> None:
        path = self.root / relative_path
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text, f"fixture text not found in {relative_path}: {old}")
        path.write_text(text.replace(old, new, 1), encoding="utf-8")

    def append_text(self, relative_path: str, addition: str) -> None:
        path = self.root / relative_path
        path.write_text(path.read_text(encoding="utf-8") + addition, encoding="utf-8")

    def run_checker(self) -> tuple[int, str]:
        CHECKER.ERRORS.clear()
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            result = CHECKER.main()
        return result, output.getvalue()

    def assert_mutation_rejected(self, relative_path: str, old: str, new: str, message: str) -> None:
        self.mutate_once(relative_path, old, new)
        code, output = self.run_checker()
        self.assertNotEqual(code, 0, output)
        self.assertIn(message, output)

    def mutate_in_line(self, relative_path: str, line_prefix: str, old: str, new: str) -> None:
        path = self.root / relative_path
        lines = path.read_text(encoding="utf-8").splitlines()
        for index, line in enumerate(lines):
            if line.startswith(line_prefix):
                self.assertIn(old, line, f"fixture text not found in {relative_path}: {old}")
                lines[index] = line.replace(old, new, 1)
                path.write_text("\n".join(lines) + "\n", encoding="utf-8")
                return
        self.fail(f"fixture line not found in {relative_path}: {line_prefix}")

    def test_unmodified_snapshot_passes(self) -> None:
        code, output = self.run_checker()
        self.assertEqual(code, 0, output)

    def test_pagination_contract_rejects_source_and_trace_mutations(self) -> None:
        cases = (
            ("docs/api/service-b-contract.md", "`limit`（1〜100、既定100）", "`limit`（1〜1000、既定100）", "pagination contract"),
            ("docs/api/service-b-v1.openapi.yaml", "          maximum: 100\n", "          maximum: 1000\n", "pagination OpenAPI"),
            ("docs/design/api-proxy.md", "`limit`（1〜100の十進整数）", "`limit`（1〜1000の十進整数）", "pagination proxy"),
            ("docs/testing/acceptance-tests.md", "一覧limit 1〜100", "一覧limit 1〜1000", "pagination acceptance"),
            ("docs/testing/test-case-records.md", "一覧limit 1〜100", "一覧limit 1〜1000", "pagination record"),
            ("docs/testing/acceptance-tests.md", "合成一覧100件の各ページが2 MiB以下", "合成一覧1000件の各ページが2 MiB以下", "pagination size acceptance"),
            ("docs/testing/test-case-records.md", "合成一覧100件の各ページが2 MiB以下", "合成一覧1000件の各ページが2 MiB以下", "pagination size record"),
        )
        for path, old, new, message in cases:
            with self.subTest(path=path):
                self.mutate_once(path, old, new)
                code, output = self.run_checker()
                self.assertNotEqual(code, 0, output)
                self.assertIn(message, output)
                self.mutate_once(path, new, old)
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

    def test_phase1_registry_entries_cannot_be_dropped(self) -> None:
        for invariant in ("INV-PHASE1-DIRECT", "INV-PHASE1-TRANSACTION"):
            with self.subTest(invariant=invariant):
                self.mutate_once(
                    "docs/reviews/phase-0-consistency-matrix.md",
                    f"| {invariant} |", f"| {invariant}-REMOVED |",
                )
                code, output = self.run_checker()
                self.assertNotEqual(code, 0, output)
                self.assertIn(f"invariant registry must include {invariant}", output)
                self.mutate_once(
                    "docs/reviews/phase-0-consistency-matrix.md",
                    f"| {invariant}-REMOVED |", f"| {invariant} |",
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
            "path+query 7000/7001 characters",
            "path+query 7001/7002 characters",
            "TC-037 proxy boundaries is missing required contract: path+query 7000/7001 characters",
        )

    def test_payload_guard_rejects_before_relay_or_prod(self) -> None:
        self.assert_mutation_rejected(
            "docs/testing/test-case-records.md",
            "Lambda① invokeとProd HTTPが0回",
            "Lambda① invokeとProd HTTPが1回",
            "TC-037 record authorizer isolation is missing required contract",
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

    def test_authorizer_content_length_cap_matches_raw_body_contract(self) -> None:
        self.assert_mutation_rejected(
            "docs/design/api-proxy.md",
            "| Lambda⑥ Content-Length authorizer maximum | 2,097,152 bytes |",
            "| Lambda⑥ Content-Length authorizer maximum | 3,145,728 bytes |",
            "Lambda⑥ Content-Length authorizer maximum must equal 2097152; found 3145728",
        )

    def test_private_api_header_quota_uses_aws_byte_limit(self) -> None:
        self.assert_mutation_rejected(
            "docs/design/api-proxy.md",
            "| Request combined header values maximum | 7,500 bytes |",
            "| Request combined header values maximum | 8,001 bytes |",
            "Request combined header values maximum must equal 7500; found 8001",
        )

    def test_private_api_url_limit_reserves_fixed_authority(self) -> None:
        self.assert_mutation_rejected(
            "docs/design/api-proxy.md",
            "| Request path+query maximum | 7,000 characters |",
            "| Request path+query maximum | 8,193 characters |",
            "Request path+query maximum must equal 7000; found 8193",
        )

    def test_tc037_uses_private_api_header_byte_boundary(self) -> None:
        self.assert_mutation_rejected(
            "docs/testing/test-case-records.md",
            "combined header values 7500/7501 UTF-8 bytes",
            "combined header values 7501/7502 UTF-8 bytes",
            "TC-037 proxy boundaries is missing required contract: combined header values 7500/7501 UTF-8 bytes",
        )

    def test_authorizer_does_not_exceed_body_limit_when_other_copy_remains(self) -> None:
        self.assert_mutation_rejected(
            "docs/design/api-proxy.md",
            "| JSON request body maximum | 2,097,152 bytes |",
            "| JSON request body maximum | 3,145,728 bytes |",
            "authorizer body limit differs from FR-013 and TC-037",
        )

    def test_migration_cutover_requires_recorded_payload_poc_pass(self) -> None:
        self.assert_mutation_rejected(
            "docs/operations/migration.md",
            "TC-037 PoC合格記録",
            "TC-037 PoC記録",
            "migration cutover PoC gate is missing required contract: TC-037 PoC合格記録",
        )

    def test_group_reopen_runbook_reserves_persistent_round_before_release(self) -> None:
        self.assert_mutation_rejected(
            "docs/operations/runbooks.md",
            "manualReplayRoundsConsumed < 3",
            "manualReplayRoundsConsumed < 30",
            "manual replay runbook: manualReplayRoundsConsumed must remain a persistent maximum of 3",
        )

    def test_complete_branch_cannot_release_or_resume_before_common_gate(self) -> None:
        self.mutate_in_line(
            "docs/operations/runbooks.md",
            "4. `MirrorGroupBlocks`",
            "COMPLETE",
            "COMPLETEの場合はGroupを解除し、failure sourceを削除してmain ESMを再開する。COMPLETE",
        )
        code, output = self.run_checker()
        self.assertNotEqual(code, 0, output)
        self.assertIn("manual replay branch 4 has premature side effects:", output)

    def test_tc037_acceptance_requires_request_event_boundary(self) -> None:
        self.assert_mutation_rejected(
            "docs/testing/acceptance-tests.md",
            "serialized Lambda request/response envelope 5 MiB/5 MiB+1",
            "serialized Lambda response envelope 5 MiB/5 MiB+1",
            "TC-037 acceptance request event boundary",
        )

    def test_short_requirement_reference_is_rejected(self) -> None:
        self.mutate_in_line("docs/testing/acceptance-tests.md", "| TC-004 |", "PF-001", "PF-001/PF-1")
        code, output = self.run_checker()
        self.assertNotEqual(code, 0, output)
        self.assertIn("malformed requirement reference PF-1", output)

    def test_cost_monthly_hours_cannot_drift_from_table(self) -> None:
        self.assert_mutation_rejected(
            "docs/cost/estimate.md",
            "720時間/月",
            "730時間/月",
            "cost hours differ",
        )

    def test_endpoint_cost_quantity_and_unit_rate_match_total(self) -> None:
        self.assert_mutation_rejected(
            "docs/cost/estimate.md",
            "16 endpoint-AZ × $0.014/h",
            "16 endpoint-AZ × $0.015/h",
            "cost endpoint subtotal differs",
        )

    def test_endpoint_count_matches_network_profile(self) -> None:
        self.assert_mutation_rejected(
            "docs/design/network-dns-tls.md",
            "Common 8、Prod 4、UAT 4、計16 endpoint-AZ",
            "Common 9、Prod 4、UAT 4、計17 endpoint-AZ",
            "cost endpoint quantities differ",
        )

    def test_tc037_strategy_keeps_method_arn_boundary(self) -> None:
        self.assert_mutation_rejected(
            "docs/testing/test-strategy.md",
            "method ARN 1600/1601 bytes",
            "method ARN境界",
            "TC-037 strategy boundaries is missing required contract",
        )

    def test_replay_resume_does_not_reserve_a_second_round(self) -> None:
        self.assert_mutation_rejected(
            "docs/operations/runbooks.md",
            "既存予約は再利用して再加算しない",
            "予約を再加算する",
            "manual replay reservation reuse is missing required contract",
        )

    def test_replay_handover_fences_stale_owner(self) -> None:
        self.assert_mutation_rejected(
            "docs/operations/runbooks.md",
            "旧所有者の続行を拒否",
            "旧所有者の続行を許可",
            "manual replay operator handover is missing required contract",
        )

    def test_replay_operator_requires_event_source_mapping_permission(self) -> None:
        self.assert_mutation_rejected(
            "docs/design/iam-security.md",
            "`lambda:GetEventSourceMapping`/`lambda:UpdateEventSourceMapping`、Main queue ARN限定",
            "`lambda:GetEventSourceMapping`、Main queue ARN限定",
            "manual replay operator IAM Group round reservation is missing required contract: lambda:UpdateEventSourceMapping",
        )

    def test_perf_strategy_protects_client_p95_formula(self) -> None:
        self.assert_mutation_rejected(
            "docs/testing/test-strategy.md",
            "direct baseline p95を引き",
            "direct baselineを記録し",
            "PF-001 strategy measurement is missing required contract",
        )

    def test_migration_strategy_protects_dns_timestamp(self) -> None:
        self.assert_mutation_rejected(
            "docs/testing/test-strategy.md",
            "INSYNC",
            "状態を確認",
            "TC-021 migration test strategy is missing required contract",
        )

    def test_retry_registry_requires_database_dependency(self) -> None:
        self.assert_mutation_rejected(
            "docs/reviews/phase-0-consistency-matrix.md",
            "[DB](../design/database.md)、[requirements]",
            "[requirements]",
            "INV-RETRY-BUDGET is missing dependency links",
        )

    def test_replay_rejects_duplicate_step_number(self) -> None:
        self.assert_mutation_rejected(
            "docs/operations/runbooks.md",
            "4. `MirrorGroupBlocks`",
            "4. Groupを解除する。\n4. `MirrorGroupBlocks`",
            "manual replay runbook steps must be unique",
        )

    def test_replay_reservation_cannot_release_the_group(self) -> None:
        self.mutate_in_line("docs/operations/runbooks.md", "5. 両分岐共通で", "を確認する。", "を確認する。Groupを解除する。")
        code, output = self.run_checker()
        self.assertNotEqual(code, 0, output)
        self.assertIn("manual replay branch 5 has premature side effects", output)

    def test_registry_requires_discoverable_test_class(self) -> None:
        self.assert_mutation_rejected(
            "scripts/verification/test_service_a_freeze.py",
            "class ServiceAEndpointAllowlistTests(unittest.TestCase):",
            "class ServiceAEndpointAllowlistTests:",
            "INV-SERVICE-A-FREEZE regression test is missing: ServiceAEndpointAllowlistTests",
        )

    def test_lowercase_requirement_reference_is_rejected(self) -> None:
        self.mutate_in_line("docs/testing/acceptance-tests.md", "| TC-004 |", "PF-001", "PF-001/pf-001")
        code, output = self.run_checker()
        self.assertNotEqual(code, 0, output)
        self.assertIn("malformed requirement reference pf-001", output)

    def test_markdown_parentheses_in_target_and_title(self) -> None:
        (self.root / "docs/example(v1).md").write_text("# Fixture\n", encoding="utf-8")
        self.append_text("README.md", "\n[fixture](docs/example(v1).md (caption))\n")
        code, output = self.run_checker()
        self.assertEqual(code, 0, output)
        self.append_text("README.md", "\n[missing](docs/no-such-file(v2).md (caption))\n")
        code, output = self.run_checker()
        self.assertNotEqual(code, 0, output)
        self.assertIn("broken local Markdown path: README.md -> docs/no-such-file(v2).md", output)

    def test_replay_role_requires_a_protected_workflow(self) -> None:
        self.assert_mutation_rejected(
            "docs/design/iam-security.md",
            "人間のoperatorに付与しない",
            "人間のoperatorに付与する",
            "manual replay protected workflow is missing required contract",
        )

    def test_tc037_strategy_requires_authorizer_413(self) -> None:
        self.assert_mutation_rejected(
            "docs/testing/test-strategy.md", "Lambda⑥で413", "Lambda⑥で502",
            "TC-037 strategy boundaries is missing required contract: Lambda⑥で413",
        )

    def test_manual_replay_requires_trusted_reusable_workflow(self) -> None:
        self.assert_mutation_rejected(
            "docs/design/iam-security.md",
            "token.actions.githubusercontent.com:job_workflow_ref",
            "token.actions.githubusercontent.com:workflow",
            "manual replay protected workflow is missing required contract: token.actions.githubusercontent.com:job_workflow_ref",
        )

    def test_manual_replay_stops_when_inflight_is_unknown(self) -> None:
        self.assert_mutation_rejected(
            "docs/operations/runbooks.md", "近似値の非ゼロ・取得不能は停止",
            "Main queueのin-flight値が不明でも再送する",
            "manual replay quiescence is missing required contract",
        )

    def test_markdown_inline_title_keeps_target(self) -> None:
        self.append_text("README.md", '\n[仕様](docs/testing/acceptance-tests.md "受入仕様")\n')
        code, output = self.run_checker()
        self.assertEqual(code, 0, output)

    def test_group_reopen_operator_iam_has_atomic_round_condition(self) -> None:
        self.mutate_in_line(
            "docs/design/iam-security.md",
            "| DLQ operator |",
            "Group release前",
            "Group release後",
        )
        code, output = self.run_checker()
        self.assertNotEqual(code, 0, output)
        self.assertIn("manual replay operator IAM Group round reservation is missing required contract: Group release前", output)

    def test_payload_guard_has_logs_only_egress(self) -> None:
        self.assert_mutation_rejected(
            "docs/design/network-dns-tls.md",
            "| Lambda⑥ | Common CloudWatch Logs VPCE SG | 443 |",
            "| Lambda⑥ | 0.0.0.0/0 | 443 |",
            "Lambda⑥ egress must be limited to the CloudWatch Logs endpoint on TCP 443",
        )

    def test_payload_guard_steady_state_iam_has_no_eni_permissions(self) -> None:
        self.mutate_in_line(
            "docs/design/iam-security.md",
            "| Lambda⑥ Payload Guard |",
            "EC2 ENI permissionsなし",
            "EC2 ENI permissionsあり",
        )
        code, output = self.run_checker()
        self.assertNotEqual(code, 0, output)
        self.assertIn("Lambda⑥ steady-state IAM must exclude EC2 network-interface permissions", output)

    def test_payload_guard_vpc_attachment_permissions_are_temporary(self) -> None:
        self.assert_mutation_rejected(
            "docs/design/iam-security.md",
            "VPC attachment ENI permissions",
            "VPC attach permissions",
            "payload authorizer provisioning IAM is missing required contract: VPC attachment ENI permissions",
        )

    def test_requirement_and_acceptance_reference_suffixes_are_rejected(self) -> None:
        self.assert_mutation_rejected(
            "docs/testing/acceptance-tests.md",
            "FR-001/FR-003/FR-004/FR-006/CT-001",
            "FR-001x/FR-003/FR-004/FR-006/CT-001",
            "malformed requirement reference FR-001x",
        )

    def test_traceability_tc_reference_suffix_is_rejected(self) -> None:
        self.assert_mutation_rejected(
            "docs/requirements/traceability.md",
            "| FR-001 | [基本設計](../architecture/basic-design.md)、[APIプロキシ](../design/api-proxy.md) | TC-001 |",
            "| FR-001 | [基本設計](../architecture/basic-design.md)、[APIプロキシ](../design/api-proxy.md) | TC-001x |",
            "malformed TC reference TC-001x",
        )

    def test_duplicate_requirement_id_is_rejected(self) -> None:
        row = "| FR-001 | サービスAはNext.js画面からユーザーCRUDを実行する | 1 | 直接接続で登録・一覧・取得・更新・削除が成功 |"
        self.assert_mutation_rejected(
            "docs/requirements/requirements.md",
            row,
            row + "\n" + row,
            "duplicate requirement FR-001 in requirements table",
        )

    def test_review_rule_requires_same_sha_for_entire_batch(self) -> None:
        self.assert_mutation_rejected(
            ".github/agents/README.md",
            "同じcandidate SHAを同一review batchで読む",
            "reviewerごとにcandidate SHAを選び別々のbatchで読む",
            "review freeze procedure missing: same candidate SHA and batch",
        )

    def test_reference_style_markdown_links_are_checked(self) -> None:
        self.append_text("README.md", "\n\n[API specification][missing-api-spec]\n\n[missing-api-spec]: ./docs/missing-api-spec.md\n")
        baseline_code, baseline_output = self.run_checker()
        self.assertNotEqual(baseline_code, 0, baseline_output)
        self.assertIn("broken local Markdown path", baseline_output)

    def test_tc037_response_body_limit_is_guarded_in_acceptance(self) -> None:
        self.assert_mutation_rejected(
            "docs/testing/acceptance-tests.md",
            "Prod response body 2 MiB/2 MiB+1とresponse envelope 5 MiB/5 MiB+1は超過時bodyなしsanitized 502",
            "Prod response body upper boundary is not specified",
            "TC-037 acceptance response size boundary is missing required contract: Prod response body 2 MiB/2 MiB+1",
        )

    def test_tc037_response_body_limit_is_guarded_in_individual_record(self) -> None:
        self.assert_mutation_rejected(
            "docs/testing/test-case-records.md",
            "Prod response body 2 MiB/2 MiB+1",
            "Prod response upper boundary omitted",
            "TC-037 record response size boundary is missing required contract: Prod response body 2 MiB/2 MiB+1",
        )

    def test_retry_strategy_includes_execution_deadline_boundary(self) -> None:
        self.assert_mutation_rejected(
            "docs/testing/test-strategy.md",
            "27秒deadline",
            "28秒deadline",
            "retry deadline strategy is missing required contract: 27秒deadline",
        )

    def test_manual_replay_strategy_includes_persistent_reservation_and_gates(self) -> None:
        self.assert_mutation_rejected(
            "docs/testing/test-strategy.md",
            "manualReplayRoundsConsumed",
            "manualReplayRoundCounter",
            "manual replay test strategy is missing required contract: manualReplayRoundsConsumed",
        )

    def test_performance_strategy_names_timing_fields_and_aggregation(self) -> None:
        self.assert_mutation_rejected(
            "docs/testing/test-strategy.md",
            "prodHttpDurationMs",
            "prodHttpTimeMs",
            "PF-001 strategy measurement is missing required contract: prodHttpDurationMs",
        )

    def test_migration_strategy_records_continuity_evidence(self) -> None:
        self.assert_mutation_rejected(
            "docs/testing/test-strategy.md",
            "freeze artifact digest",
            "frozen artifact digest",
            "TC-021 migration test strategy is missing required contract: freeze artifact digest",
        )


if __name__ == "__main__":
    unittest.main()
