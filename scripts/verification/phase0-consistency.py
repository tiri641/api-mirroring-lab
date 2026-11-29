#!/usr/bin/env python3
"""Cross-check Phase 0 design invariants and their acceptance evidence."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parents[2]
TC_ID_RE = re.compile(r"TC-\d{3}")
TC_REFERENCE_RE = re.compile(r"(?<![A-Z0-9-])TC-\d{3}(?!\d)")
TC_PREFIX_RE = re.compile(r"^TC-")
REQ_ID_RE = re.compile(r"(?:FR|AV|PF|SE|OP|CO|MG|CT|QA)-\d{3}")
REQ_REFERENCE_RE = re.compile(r"(?<![A-Z0-9-])(?:FR|AV|PF|SE|OP|CO|MG|CT|QA)-\d{3}(?!\d)")
REQ_PREFIX_RE = re.compile(r"^(?:FR|AV|PF|SE|OP|CO|MG|CT|QA)-")
MD_LINK_RE = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
ERRORS: list[str] = []


def fail(message: str) -> None:
    ERRORS.append(message)


def split_table_row(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def read_table_rows(path: Path, id_re: re.Pattern[str], prefix_re: re.Pattern[str], label: str) -> list[tuple[str, list[str]]]:
    rows: list[tuple[str, list[str]]] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.startswith("|"):
            continue
        cells = split_table_row(line)
        if not cells or not prefix_re.match(cells[0]):
            continue
        if not id_re.fullmatch(cells[0]):
            fail(f"{path.relative_to(ROOT)}:{line_number}: malformed {label} ID {cells[0]!r}")
            continue
        rows.append((cells[0], cells))
    return rows


def table_row(rows: list[tuple[str, list[str]]], row_id: str) -> list[str]:
    matches = [cells for current_id, cells in rows if current_id == row_id]
    if len(matches) != 1:
        fail(f"expected exactly one {row_id} row, found {len(matches)}")
        return []
    return matches[0]


def require_text(label: str, text: str, required: tuple[str, ...]) -> None:
    for phrase in required:
        if phrase not in text:
            fail(f"{label} is missing required contract: {phrase}")


def extract_tc_references(label: str, cell: str) -> set[str]:
    for malformed in re.findall(r"(?<![A-Z0-9-])TC-\d{4,}(?!\d)", cell):
        fail(f"{label} contains malformed TC reference {malformed}")
    return set(TC_REFERENCE_RE.findall(cell))


def check_tc_documents() -> None:
    acceptance_path = ROOT / "docs/testing/acceptance-tests.md"
    records_path = ROOT / "docs/testing/test-case-records.md"
    traceability_path = ROOT / "docs/requirements/traceability.md"
    requirements_path = ROOT / "docs/requirements/requirements.md"
    acceptance_rows = read_table_rows(acceptance_path, TC_ID_RE, TC_PREFIX_RE, "TC")
    record_rows = read_table_rows(records_path, TC_ID_RE, TC_PREFIX_RE, "TC")
    requirement_rows = read_table_rows(requirements_path, REQ_ID_RE, REQ_PREFIX_RE, "requirement")

    acceptance_map: dict[str, set[str]] = {}
    record_map: dict[str, set[str]] = {}
    for tc, cells in acceptance_rows:
        if len(cells) < 5:
            fail(f"{acceptance_path.relative_to(ROOT)}: malformed {tc} row")
            continue
        if tc in acceptance_map:
            fail(f"duplicate {tc} in acceptance ledger")
        acceptance_map[tc] = set(REQ_REFERENCE_RE.findall(cells[2]))
        if cells[3] != "未実施":
            fail(f"{tc} acceptance status must remain 未実施 in Phase 0")

    for tc, cells in record_rows:
        if len(cells) < 9:
            fail(f"{records_path.relative_to(ROOT)}: malformed {tc} row")
            continue
        if tc in record_map:
            fail(f"duplicate {tc} in individual test records")
        record_map[tc] = set(REQ_REFERENCE_RE.findall(cells[1]))
        if cells[6] != "未実施":
            fail(f"{tc} record status must remain 未実施 in Phase 0")

    expected_tcs = {f"TC-{number:03d}" for number in range(1, 38)}
    for label, mapping in (("acceptance ledger", acceptance_map), ("individual records", record_map)):
        actual = set(mapping)
        if actual != expected_tcs:
            fail(
                f"{label} TC set mismatch: missing={sorted(expected_tcs - actual)}, "
                f"unexpected={sorted(actual - expected_tcs)}"
            )

    trace_req_map: dict[str, set[str]] = {}
    for line_number, line in enumerate(traceability_path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.startswith("|"):
            continue
        cells = split_table_row(line)
        if not cells:
            continue
        if REQ_PREFIX_RE.match(cells[0]) and not REQ_ID_RE.fullmatch(cells[0]):
            fail(f"{traceability_path.relative_to(ROOT)}:{line_number}: malformed requirement ID {cells[0]!r}")
            continue
        if len(cells) < 3 or not REQ_ID_RE.fullmatch(cells[0]):
            continue
        req = cells[0]
        if req in trace_req_map:
            fail(f"duplicate requirement {req} in traceability table")
        trace_req_map[req] = extract_tc_references(f"{req} traceability", cells[2])

    requirement_ids = {req for req, _ in requirement_rows}
    if set(trace_req_map) != requirement_ids:
        fail(
            "requirement set mismatch: "
            f"missing={sorted(requirement_ids - set(trace_req_map))}, "
            f"unexpected={sorted(set(trace_req_map) - requirement_ids)}"
        )
    for req in sorted(requirement_ids):
        if not trace_req_map.get(req):
            fail(f"{req} has no acceptance test in traceability")

    trace_tc_map: dict[str, set[str]] = {tc: set() for tc in expected_tcs}
    for req, tcs in trace_req_map.items():
        for tc in tcs:
            if tc not in expected_tcs:
                fail(f"traceability contains unexpected {tc} under {req}")
            else:
                trace_tc_map[tc].add(req)

    if set(acceptance_map) == expected_tcs and set(record_map) == expected_tcs:
        for tc in sorted(expected_tcs):
            if acceptance_map[tc] != record_map[tc]:
                fail(f"{tc} requirement set differs between acceptance and records")
            if acceptance_map[tc] != trace_tc_map[tc]:
                fail(
                    f"{tc} requirement set differs from traceability: "
                    f"ledger={sorted(acceptance_map[tc])}, trace={sorted(trace_tc_map[tc])}"
                )

    plan = (ROOT / "docs/plan/phase-0.md").read_text(encoding="utf-8")
    require_text("Phase 9 gate", plan, ("TC-001〜TC-037",))


def check_invariant_registry() -> None:
    path = ROOT / "docs/reviews/phase-0-consistency-matrix.md"
    lines = path.read_text(encoding="utf-8").splitlines()
    header = "| Invariant ID | 契約 / 正本 | 依存文書 | TC | Regression |"
    try:
        start = lines.index(header) + 2
    except ValueError:
        fail("stable invariant registry table is missing or malformed")
        return

    registry: dict[str, list[str]] = {}
    for line_number, line in enumerate(lines[start:], start + 1):
        if not line.startswith("|"):
            break
        cells = split_table_row(line)
        if not cells or not cells[0].startswith("INV-"):
            continue
        if len(cells) != 5:
            fail(f"{path.relative_to(ROOT)}:{line_number}: malformed invariant registry row")
            continue
        invariant_id = cells[0]
        if invariant_id in registry:
            fail(f"duplicate invariant registry ID {invariant_id}")
        registry[invariant_id] = cells

    expected_ids = {
        "INV-API-PAYLOAD",
        "INV-RETRY-BUDGET",
        "INV-MANUAL-REPLAY",
        "INV-SQS-PAYLOAD",
        "INV-SERVICE-A-FREEZE",
        "INV-PERF-ATTRIBUTION",
        "INV-MIGRATION-EVIDENCE",
        "INV-ENCRYPTION-COST",
        "INV-TRACEABILITY",
        "INV-REVIEW-SNAPSHOT",
    }
    for missing in sorted(expected_ids - set(registry)):
        fail(f"invariant registry must include {missing}")
    for unexpected in sorted(set(registry) - expected_ids):
        fail(f"unregistered invariant ID {unexpected}; update checker and regression set")

    test_sources = "\n".join(
        item.read_text(encoding="utf-8")
        for item in (ROOT / "scripts/verification").glob("test_*.py")
    )
    checker_source = Path(__file__).read_text(encoding="utf-8")
    for invariant_id, cells in registry.items():
        if not cells[1].strip() or not cells[2].strip() or not cells[3].strip() or not cells[4].strip():
            fail(f"{invariant_id} must declare source, dependencies, TC, and regression guard")
        if not TC_REFERENCE_RE.search(cells[3]) and "TC-001〜TC-037" not in cells[3]:
            fail(f"{invariant_id} must link at least one acceptance test")
        regressions = re.findall(r"`([^`]+)`", cells[4])
        if not regressions:
            fail(f"{invariant_id} must name a runnable regression or checker")
        for regression in regressions:
            if regression.startswith("test_") and regression not in test_sources:
                fail(f"{invariant_id} regression test is missing: {regression}")
            if regression.startswith("check_") and regression not in checker_source:
                fail(f"{invariant_id} checker function is missing: {regression}")


def check_cross_document_invariants() -> None:
    api = (ROOT / "docs/design/api-proxy.md").read_text(encoding="utf-8")
    sqs = (ROOT / "docs/design/sqs-message.md").read_text(encoding="utf-8")
    retry = (ROOT / "docs/design/retry-observability.md").read_text(encoding="utf-8")
    iam = (ROOT / "docs/design/iam-security.md").read_text(encoding="utf-8")
    network = (ROOT / "docs/design/network-dns-tls.md").read_text(encoding="utf-8")
    requirements_text = (ROOT / "docs/requirements/requirements.md").read_text(encoding="utf-8")
    acceptance_rows = read_table_rows(ROOT / "docs/testing/acceptance-tests.md", TC_ID_RE, TC_PREFIX_RE, "TC")
    record_rows = read_table_rows(ROOT / "docs/testing/test-case-records.md", TC_ID_RE, TC_PREFIX_RE, "TC")
    records_text = (ROOT / "docs/testing/test-case-records.md").read_text(encoding="utf-8")
    strategy = (ROOT / "docs/testing/test-strategy.md").read_text(encoding="utf-8")
    freeze_path = ROOT / "docs/testing/service-a-freeze.template.json"
    freeze = json.loads(freeze_path.read_text(encoding="utf-8"))
    cost = (ROOT / "docs/cost/estimate.md").read_text(encoding="utf-8")
    acceptance_004 = table_row(acceptance_rows, "TC-004")
    acceptance_009 = table_row(acceptance_rows, "TC-009")
    acceptance_010 = table_row(acceptance_rows, "TC-010")
    acceptance_029 = table_row(acceptance_rows, "TC-029")
    acceptance_030 = table_row(acceptance_rows, "TC-030")
    acceptance_037 = table_row(acceptance_rows, "TC-037")
    record_004 = table_row(record_rows, "TC-004")
    record_009 = table_row(record_rows, "TC-009")
    record_010 = table_row(record_rows, "TC-010")
    record_021 = table_row(record_rows, "TC-021")
    record_029 = table_row(record_rows, "TC-029")
    record_030 = table_row(record_rows, "TC-030")
    record_015 = table_row(record_rows, "TC-015")
    record_037 = table_row(record_rows, "TC-037")
    acceptance_015 = table_row(acceptance_rows, "TC-015")

    require_text("API payload contract", api, ("2 MiB", "5 MiB", "6 MB", "Lambda⑥", "Content-Length", "REQUEST authorizer"))
    require_text("payload authorizer contract", api, ("bodyは含まれない", "header値をserialize/logしない", "status override 413", "missing/ambiguous lengthはfail-closed"))
    require_text("payload authorizer IAM", iam, ("Lambda⑥ Payload Guard", "Lambda resource policy", "VPC/SG", "Secrets Manager", "SQS", "DynamoDB"))
    require_text("payload authorizer network", network, ("Lambda⑥ Payload GuardはVPC外", "resource policy", "Prod/UAT/Secret/SQS/DynamoDBへ通信する経路を持たない"))
    require_text("payload authorizer architecture", (ROOT / "docs/architecture/basic-design.md").read_text(encoding="utf-8"), ("REQUEST authorizer", "Lambda⑥", "413 mapping"))
    require_text("API proxy SQS contract", api, ("masked envelope body+全属性を332 KiB以下", "failure metadataを8 KiB以下", "failure queue body+全属性を340 KiB以下"))
    require_text("SQS payload source", sqs, ("元masked envelope（bodyと引き継ぐ全属性の合計）は332 KiB以下", "失敗metadataは最大8 KiB", "failure queue合計が340 KiBを超えない"))
    require_text("retry ledger size", retry, ("DynamoDB全attribute itemは350 KiB以下", "400 KB"))

    for label, cells in (("FR-006", [row for row_id, row in read_table_rows(ROOT / "docs/requirements/requirements.md", REQ_ID_RE, REQ_PREFIX_RE, "requirement") if row_id == "FR-006"]),):
        if len(cells) != 1:
            fail(f"expected exactly one {label} requirement row")
        elif not all(term in cells[0][3] for term in ("332 KiB", "8 KiB", "340 KiB", "350 KiB")):
            fail(f"{label} must state envelope, metadata, failure queue, and DynamoDB limits")

    attempt_cap = re.compile(r"(?<!\d)最大4回(?!\d)")
    if not attempt_cap.search(record_009[4]) or not attempt_cap.search(record_010[4]):
        fail("TC-009/TC-010 cumulative HTTP attempt limit must equal 4")
    require_text("retry contract", requirements_text, ("httpAttemptSlotsConsumed", "残り8秒未満"))
    require_text("retry strategy", strategy, ("httpAttemptSlotsConsumed", "SQS再配信"))
    require_text("retry deadline record", " ".join(record_009[3:5]), ("27秒", "8秒未満", "追加HTTP枠なし"))
    require_text("failure classification", record_010[3], ("3xxは`redirect`", "501/505は`unsupportedHttp`"))

    replay_counter_contracts = (
        ("manualReplayAttemptsConsumed", sqs, "manual replay ledger"),
        ("manualReplayAttemptsConsumed", iam, "manual replay IAM"),
        ("manualReplayRoundsConsumed", sqs, "manual replay ledger"),
        ("manualReplayRoundsConsumed", iam, "manual replay IAM"),
    )
    for counter, source, label in replay_counter_contracts:
        limits = re.findall(rf"\b{re.escape(counter)}\s*<\s*(\d+)\b", source)
        if not limits or any(limit != "3" for limit in limits):
            fail(f"{label}: {counter} must remain a persistent maximum of 3")
    require_text("manual replay ledger", sqs, ("attemptIdでも拒否", "4回目"))
    require_text(
        "TC-029 replay gates",
        " ".join(record_029),
        ("ESM Disabled", "executions=0", "in-flight=0", "version一致", "manualReplayAttemptsConsumed", "manualReplayRoundsConsumed", "4回目"),
    )
    require_text(
        "TC-029 acceptance gates",
        " ".join(acceptance_029),
        ("ESM Disabled", "executions=0", "in-flight=0", "version一致", "manualReplayAttemptsConsumed", "manualReplayRoundsConsumed", "4回目"),
    )

    for edge in (
        "| Service A ALB SG | Service A task SG | 3000 |",
        "| Prod ALB SG | Prod ECS task SG | 8080 |",
        "| UAT ALB SG | UAT ECS task SG | 8080 |",
    ):
        if edge not in network:
            fail(f"network design is missing ALB target egress: {edge}")

    require_text("TC-030 SQS boundaries", " ".join(record_030 + acceptance_030), ("332 KiB/332 KiB+1", "8 KiB/8 KiB+1", "340 KiB/340 KiB+1", "350 KiB/350 KiB+1"))
    require_text("TC-037 proxy boundaries", " ".join(record_037), ("2 MiB/2 MiB+1", "path+query 10 KiB/10 KiB+1", "headers 8 KiB/8 KiB+1", "5 MiB/5 MiB+1"))
    require_text("TC-037 acceptance authorizer isolation", " ".join(acceptance_037), ("Content-Length", "Lambda①", "Prod HTTP", "0回", "chunked", "DNS切替を禁止"))
    require_text("TC-037 record authorizer isolation", " ".join(record_037), ("Content-Length", "Lambda①", "Prod HTTP", "0回", "chunked", "DNS切替を禁止"))
    require_text("TC-015 acceptance authorizer IAM", " ".join(acceptance_015), ("Lambda①〜⑥", "Lambda⑥", "API invoke resource policy限定", "VPC/Secret/SQS権限なし"))
    require_text("TC-015 record authorizer IAM", " ".join(record_015), ("Lambda①〜⑥", "Lambda⑥", "resource-based invoke permission", "no VPC/no secret"))

    if freeze.get("allowedRuntimeConfigPaths") != ["SERVICE_B_BASE_URL"]:
        fail("Service A freeze exceptions must allow SERVICE_B_BASE_URL only")
    if freeze.get("allowedServiceBOrigins") != ["https://api.example.internal"]:
        fail("freeze manifest origins must be exact HTTPS origins")
    if "SERVICE_B_AUTH_SECRET_ARN" in json.dumps(freeze):
        fail("Service A freeze exceptions must not allow changing the authentication Secret ARN")

    for label, cells in (("acceptance", acceptance_004), ("record", record_004)):
        require_text(f"TC-004 performance {label}", " ".join(cells), ("p50", "p95", "p99", "同期Prod HTTP", "SQS enqueue待ち時間", "300ms"))
    tc017 = table_row(acceptance_rows, "TC-017")
    require_text("TC-017 alarm acceptance", " ".join(tc017), ("0/1 breach", "2/3", "3/3"))
    require_text("TC-021 migration record", " ".join(record_021), ("1秒間隔", "最大連続gap", "失敗数", "auth成功結果", "mirror停止/再開時刻", "停止継続時間"))

    require_text("encryption design", iam, ("CloudWatch LogsはCloudWatch Logsの標準サービス管理暗号化", "`SSE-SQS`", "Customer managed KMS keyおよびSQS `SSE-KMS`は採用しない"))
    require_text("cost encryption assumption", cost, ("SSE-SQS", "Customer managed KMS key", "SSE-KMS"))
    if "AWS管理SQSキー" in iam:
        fail("IAM design contains ambiguous AWS-managed SQS encryption wording")
    if "Gitleaks workflow" not in (ROOT / "docs/reviews/pr-1-review.md").read_text(encoding="utf-8"):
        fail("review record must distinguish secret-scan workflow presence from execution evidence")


def check_markdown() -> None:
    candidates = [ROOT / "AGENTS.md", ROOT / "README.md"]
    candidates.extend((ROOT / "docs").rglob("*.md"))
    candidates.extend((ROOT / ".github/agents").glob("*.md"))
    for path in sorted(set(candidates)):
        if not path.is_file():
            continue
        data = path.read_bytes()
        if data.rstrip(b"\n").endswith(bytes((92, 110))):
            fail(f"literal backslash-n at end of document: {path.relative_to(ROOT)}")
        text = data.decode("utf-8")
        fences = sum(1 for line in text.splitlines() if line.startswith("```") or line.startswith("~~~"))
        if fences % 2:
            fail(f"unbalanced Markdown code fence: {path.relative_to(ROOT)}")
        for target in MD_LINK_RE.findall(text):
            target = target.strip().strip("<>")
            parsed = urlsplit(target)
            if parsed.scheme or parsed.netloc or not parsed.path:
                continue
            linked_path = (path.parent / unquote(parsed.path)).resolve()
            try:
                linked_path.relative_to(ROOT)
            except ValueError:
                fail(f"link escapes repository root: {path.relative_to(ROOT)} -> {target}")
                continue
            if not linked_path.exists():
                fail(f"broken local Markdown path: {path.relative_to(ROOT)} -> {target}")


def check_review_freeze_procedure() -> None:
    readme = (ROOT / ".github/agents/README.md").read_text(encoding="utf-8")
    required = (
        "candidate SHA",
        "git diff --check <base SHA> <candidate SHA>",
        "branch/worktreeがclean",
        "レビュー開始後はworktreeを変更しない",
        "Invariant ID",
    )
    for phrase in required:
        if phrase not in readme:
            fail(f"review freeze procedure missing: {phrase}")


def check_encryption_cost_modes() -> None:
    iam = (ROOT / "docs/design/iam-security.md").read_text(encoding="utf-8")
    cost = (ROOT / "docs/cost/estimate.md").read_text(encoding="utf-8")
    expected_modes = (
        "`SSE-SQS`",
        "Customer managed KMS key",
        "SQS `SSE-KMS`",
        "CloudWatch Logs",
        "AWS管理KMS key",
    )
    for mode in expected_modes:
        if mode not in iam:
            fail(f"IAM encryption contract is missing: {mode}")
        if mode not in cost:
            fail(f"cost encryption contract is missing: {mode}")


def check_secret_scan_workflow() -> None:
    workflow = (ROOT / ".github/workflows/secret-scan.yml").read_text(encoding="utf-8")
    required = (
        "workflow_dispatch:",
        "schedule:",
        "pull-requests: read",
        "GITLEAKS_ENABLE_COMMENTS: 'false'",
        "GITLEAKS_ENABLE_UPLOAD_ARTIFACT: 'false'",
        "--all --full-history",
        "git --redact",
        "dir --redact",
        "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1",
    )
    for item in required:
        if item not in workflow:
            fail(f"secret-scan workflow missing required setting: {item}")


def main() -> int:
    ERRORS.clear()
    check_tc_documents()
    check_invariant_registry()
    check_cross_document_invariants()
    check_markdown()
    check_review_freeze_procedure()
    check_encryption_cost_modes()
    check_secret_scan_workflow()
    if ERRORS:
        for error in ERRORS:
            print(f"ERROR: {error}")
        return 1
    print("Phase 0 static checks passed: exact IDs/traceability, numeric and boundary invariants, replay gates, API freeze origin, local Markdown paths/fences, and secret-scan policy. Markdown fragments are not validated.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
