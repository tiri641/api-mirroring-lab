#!/usr/bin/env python3
"""Cross-check Phase 0 design invariants and their acceptance evidence."""

from __future__ import annotations

import ast
import json
import re
import sys
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parents[2]
TC_ID_RE = re.compile(r"TC-\d{3}")
TC_REFERENCE_RE = re.compile(r"(?<![A-Za-z0-9-])TC-\d{3}(?![A-Za-z0-9-])")
TC_REFERENCE_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9-])TC-[A-Za-z0-9-]+", re.IGNORECASE)
TC_PREFIX_RE = re.compile(r"^TC-")
REQ_ID_RE = re.compile(r"(?:FR|AV|PF|SE|OP|CO|MG|CT|QA)-\d{3}")
REQ_REFERENCE_RE = re.compile(r"(?<![A-Za-z0-9-])(?:FR|AV|PF|SE|OP|CO|MG|CT|QA)-\d{3}(?![A-Za-z0-9-])")
REQ_REFERENCE_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9-])(?:FR|AV|PF|SE|OP|CO|MG|CT|QA)-[A-Za-z0-9-]+", re.IGNORECASE)
REQ_PREFIX_RE = re.compile(r"^(?:FR|AV|PF|SE|OP|CO|MG|CT|QA)-")
MD_LINK_RE = re.compile(
    r'''\[[^\]]*\]\([ \t]*(<[^>]+>|(?:[^\s()]|\([^()\s]*\))+)(?:[ \t]+(?:"[^"]*"|'[^']*'|\([^()]*\)))?[ \t]*\)'''
)
MD_REFERENCE_DEF_RE = re.compile(r"(?m)^ {0,3}\[([^\]]+)\]:[ \t]*(<[^>]+>|\S+)")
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


def numeric_table_limit(text: str, label: str, unit: str) -> int | None:
    matches = re.findall(
        rf"^\|\s*{re.escape(label)}\s*\|\s*([0-9,]+)\s+{re.escape(unit)}\s*\|$",
        text,
        re.MULTILINE,
    )
    if len(matches) != 1:
        fail(f"API limit table must contain exactly one {label} value in {unit}")
        return None
    return int(matches[0].replace(",", ""))


def extract_tc_references(label: str, cell: str) -> set[str]:
    for malformed in TC_REFERENCE_TOKEN_RE.findall(cell):
        if TC_ID_RE.fullmatch(malformed):
            continue
        fail(f"{label} contains malformed TC reference {malformed}")
    return set(TC_REFERENCE_RE.findall(cell))


def extract_requirement_references(label: str, cell: str) -> set[str]:
    for malformed in REQ_REFERENCE_TOKEN_RE.findall(cell):
        if REQ_ID_RE.fullmatch(malformed):
            continue
        fail(f"{label} contains malformed requirement reference {malformed}")
    return set(REQ_REFERENCE_RE.findall(cell))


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
        acceptance_map[tc] = extract_requirement_references(f"{tc} acceptance", cells[2])
        if cells[3] != "未実施":
            fail(f"{tc} acceptance status must remain 未実施 in Phase 0")

    for tc, cells in record_rows:
        if len(cells) < 9:
            fail(f"{records_path.relative_to(ROOT)}: malformed {tc} row")
            continue
        if tc in record_map:
            fail(f"duplicate {tc} in individual test records")
        record_map[tc] = extract_requirement_references(f"{tc} record", cells[1])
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

    requirement_row_ids = [req for req, _ in requirement_rows]
    seen_requirement_ids: set[str] = set()
    for req in requirement_row_ids:
        if req in seen_requirement_ids:
            fail(f"duplicate requirement {req} in requirements table")
        seen_requirement_ids.add(req)
    requirement_ids = set(requirement_row_ids)
    families = {"FR": 13, "AV": 5, "PF": 4, "SE": 4, "OP": 3, "CO": 1, "MG": 1, "CT": 1, "QA": 1}
    expected_requirements = {
        f"{family}-{number:03d}"
        for family, count in families.items()
        for number in range(1, count + 1)
    }
    if requirement_ids != expected_requirements:
        fail(f"requirements inventory mismatch: missing={sorted(expected_requirements - requirement_ids)}, "
             f"unexpected={sorted(requirement_ids - expected_requirements)}")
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
        "INV-PHASE1-DIRECT",
        "INV-PHASE1-TRANSACTION",
        "INV-PHASE1-PAGINATION",
    }
    for missing in sorted(expected_ids - set(registry)):
        fail(f"invariant registry must include {missing}")
    for unexpected in sorted(set(registry) - expected_ids):
        fail(f"unregistered invariant ID {unexpected}; update checker and regression set")

    test_symbols = set()
    for item in (ROOT / "scripts/verification").glob("test_*.py"):
        for cls in (node for node in ast.parse(item.read_text(encoding="utf-8")).body if isinstance(node, ast.ClassDef)):
            if not any(
                isinstance(base, ast.Attribute) and isinstance(base.value, ast.Name)
                and base.value.id == "unittest" and base.attr == "TestCase"
                for base in cls.bases
            ):
                continue
            test_symbols.add(cls.name)
            seen = set()
            for method in (node for node in cls.body if isinstance(node, ast.FunctionDef) and node.name.startswith("test_")):
                if method.name in seen:
                    fail(f"{item.name}: duplicate test {cls.name}.{method.name}")
                seen.add(method.name)
            test_symbols.update(seen)
    required_dependencies = {
        "INV-API-PAYLOAD": (
            "../requirements/requirements.md",
            "../architecture/basic-design.md",
            "../testing/test-strategy.md",
            "../design/iam-security.md",
            "../design/network-dns-tls.md",
            "../operations/migration.md",
        ),
        "INV-RETRY-BUDGET": (
            "../design/sqs-message.md",
            "../design/database.md",
            "../requirements/requirements.md",
            "../testing/test-case-records.md",
        ),
        "INV-MANUAL-REPLAY": (
            "../design/iam-security.md",
            "../operations/runbooks.md",
            "../design/masking-idempotency.md",
            "../testing/acceptance-tests.md",
            "../testing/test-case-records.md",
            "../testing/test-strategy.md",
        ),
        "INV-SQS-PAYLOAD": (
            "../design/api-proxy.md",
            "../requirements/requirements.md",
            "../design/retry-observability.md",
        ),
        "INV-SERVICE-A-FREEZE": (
            "../../scripts/verification/service_a_freeze.py",
            "../operations/migration.md",
            "../testing/test-case-records.md",
        ),
        "INV-PERF-ATTRIBUTION": (
            "../testing/acceptance-tests.md",
            "../testing/test-strategy.md",
            "../requirements/requirements.md",
            "../design/retry-observability.md",
        ),
        "INV-MIGRATION-EVIDENCE": (
            "../testing/test-case-records.md",
            "../testing/acceptance-tests.md",
            "../testing/test-strategy.md",
        ),
        "INV-ENCRYPTION-COST": (
            "../cost/estimate.md",
            "../adr/008-lab-cost-profile.md",
            "../design/network-dns-tls.md",
        ),
        "INV-TRACEABILITY": (
            "../requirements/requirements.md",
            "../testing/acceptance-tests.md",
            "../testing/test-case-records.md",
            "../plan/phase-0.md",
        ),
        "INV-REVIEW-SNAPSHOT": (
            "./pr-1-review.md",
            "../../scripts/verification/phase0-consistency.py",
        ),
        "INV-PHASE1-DIRECT": (
            "../api/service-b-v1.openapi.yaml",
            "../architecture/basic-design.md",
            "../plan/phase-1.md",
            "../testing/phase-1-record.md",
        ),
        "INV-PHASE1-TRANSACTION": (
            "../api/service-b-contract.md",
            "../api/service-b-v1.openapi.yaml",
            "../plan/phase-1.md",
            "../testing/phase-1-record.md",
        ),
        "INV-PHASE1-PAGINATION": (
            "../api/service-b-v1.openapi.yaml",
            "../design/api-proxy.md",
            "../testing/acceptance-tests.md",
            "../testing/test-case-records.md",
            "../adr/009-bounded-user-list.md",
        ),
    }
    checker_source = Path(__file__).read_text(encoding="utf-8")
    for invariant_id, cells in registry.items():
        dependencies = set(MD_LINK_RE.findall(cells[2]))
        if not dependencies or not set(required_dependencies.get(invariant_id, ())) <= dependencies:
            fail(f"{invariant_id} is missing dependency links")
        if not cells[1].strip() or not cells[2].strip() or not cells[3].strip() or not cells[4].strip():
            fail(f"{invariant_id} must declare source, dependencies, TC, and regression guard")
        if not TC_REFERENCE_RE.search(cells[3]) and "TC-001〜TC-037" not in cells[3]:
            fail(f"{invariant_id} must link at least one acceptance test")
        regressions = re.findall(r"`([^`]+)`", cells[4])
        if not regressions:
            fail(f"{invariant_id} must name a runnable regression or checker")
        for regression in regressions:
            if not regression.startswith("check_") and regression not in test_symbols:
                fail(f"{invariant_id} regression test is missing: {regression}")
            if regression.startswith("check_") and regression not in checker_source:
                fail(f"{invariant_id} checker function is missing: {regression}")


def check_pagination_contract() -> None:
    checks = (
        ("docs/api/service-b-contract.md", "| `GET /users` |", ("`limit`（1〜100、既定100）", "`after`", "`nextCursor`"), "pagination contract"),
        ("docs/design/api-proxy.md", "   `GET /users`では", ("`limit`（1〜100の十進整数）", "`after`", "重複"), "pagination proxy"),
        ("docs/testing/acceptance-tests.md", "| TC-025 |", ("一覧limit 1〜100、", "after/nextCursor", "直接/Relay"), "pagination acceptance"),
        ("docs/testing/test-case-records.md", "| TC-025 |", ("一覧limit 1〜100、", "after/nextCursor", "直接/Relay"), "pagination record"),
        ("docs/testing/acceptance-tests.md", "| TC-037 |", ("合成一覧100件の各ページが2 MiB以下", "JSON escape"), "pagination size acceptance"),
        ("docs/testing/test-case-records.md", "| TC-037 |", ("合成一覧100件の各ページが2 MiB以下", "JSON escape"), "pagination size record"),
    )
    for name, prefix, required, label in checks:
        lines = (ROOT / name).read_text(encoding="utf-8").splitlines()
        matching = [line for line in lines if line.startswith(prefix)]
        if len(matching) != 1 or any(token not in matching[0] for token in required):
            fail(f"{label} is missing required contract")
    openapi = (ROOT / "docs/api/service-b-v1.openapi.yaml").read_text(encoding="utf-8")
    section = openapi.split("  /users:\n", 1)[-1].split("    post:\n", 1)[0]
    for token in ("        - name: limit\n", "          minimum: 1\n", "          maximum: 100\n", "          default: 100\n", "        - name: after\n", "                required: [items, nextCursor]\n", "                    maxItems: 100\n"):
        if token not in section:
            fail("pagination OpenAPI is missing required contract")
            break


def check_cross_document_invariants() -> None:
    api = (ROOT / "docs/design/api-proxy.md").read_text(encoding="utf-8")
    sqs = (ROOT / "docs/design/sqs-message.md").read_text(encoding="utf-8")
    retry = (ROOT / "docs/design/retry-observability.md").read_text(encoding="utf-8")
    iam = (ROOT / "docs/design/iam-security.md").read_text(encoding="utf-8")
    network = (ROOT / "docs/design/network-dns-tls.md").read_text(encoding="utf-8")
    runbooks = (ROOT / "docs/operations/runbooks.md").read_text(encoding="utf-8")
    migration = (ROOT / "docs/operations/migration.md").read_text(encoding="utf-8")
    requirements_text = (ROOT / "docs/requirements/requirements.md").read_text(encoding="utf-8")
    requirement_rows = read_table_rows(
        ROOT / "docs/requirements/requirements.md",
        REQ_ID_RE,
        REQ_PREFIX_RE,
        "requirement",
    )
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
    require_text("payload authorizer contract", api, ("bodyは含まれない", "header値をserialize/logしない", "status override 413", "Content-Length limit=2,097,152 bytes", "bodyless GET/DELETEはContent-Lengthなしまたは0だけ許可"))
    lambda6_iam_rows = [line for line in iam.splitlines() if line.startswith("| Lambda⑥ Payload Guard |")]
    if len(lambda6_iam_rows) != 1:
        fail("IAM design must contain exactly one Lambda⑥ Payload Guard role row")
    else:
        lambda6_iam = lambda6_iam_rows[0]
        require_text("payload authorizer IAM", lambda6_iam, ("Lambda resource policy", "steady-state execution roleにEC2 ENI permissionsなし", "Secrets Manager", "SQS", "DynamoDB", "internet/任意public egress"))
        if "EC2 ENI permissionsあり" in lambda6_iam:
            fail("Lambda⑥ steady-state IAM must exclude EC2 network-interface permissions")
    require_text("payload authorizer provisioning IAM", iam, ("VPC attachment ENI permissions", "attach完了後のCDK follow-upで除去"))
    require_text(
        "payload authorizer network",
        network,
        (
            "Lambda⑥ Payload GuardはCommon VPCのisolated subnet",
            "CloudWatch Logs VPCE SGへのTCP 443だけ",
            "NAT/Internet Gateway/public routeは置かず",
            "Prod/UAT/その他resourceへの接続を拒否",
        ),
    )
    require_text("payload authorizer architecture", (ROOT / "docs/architecture/basic-design.md").read_text(encoding="utf-8"), ("REQUEST authorizer", "Lambda⑥", "413 mapping"))
    require_text("API proxy SQS contract", api, ("masked envelope body+全属性を332 KiB以下", "failure metadataを8 KiB以下", "failure queue body+全属性を340 KiB以下"))
    require_text("SQS payload source", sqs, ("元masked envelope（bodyと引き継ぐ全属性の合計）は332 KiB以下", "失敗metadataは最大8 KiB", "failure queue合計が340 KiBを超えない"))
    require_text("retry ledger size", retry, ("DynamoDB全attribute itemは350 KiB以下", "400 KB"))

    numeric_limits = {
        "JSON request body maximum": (numeric_table_limit(api, "JSON request body maximum", "bytes"), 2_097_152),
        "Lambda⑥ Content-Length authorizer maximum": (numeric_table_limit(api, "Lambda⑥ Content-Length authorizer maximum", "bytes"), 2_097_152),
        "Prod response body maximum": (numeric_table_limit(api, "Prod response body maximum", "bytes"), 2_097_152),
        "Request path+query maximum": (numeric_table_limit(api, "Request path+query maximum", "characters"), 7_000),
        "Request combined header values maximum": (numeric_table_limit(api, "Request combined header values maximum", "bytes"), 7_500),
        "Private API URL hard maximum": (numeric_table_limit(api, "Private API URL hard maximum", "characters"), 8_192),
        "Private API combined header values hard quota": (numeric_table_limit(api, "Private API combined header values hard quota", "bytes"), 8_000),
        "REST API method ARN hard quota": (numeric_table_limit(api, "REST API method ARN hard quota", "bytes"), 1_600),
        "Serialized Lambda① request/response envelope maximum": (numeric_table_limit(api, "Serialized Lambda① request/response envelope maximum", "MiB"), 5),
        "Reserved authority/stage/mapping overhead": (numeric_table_limit(api, "Reserved authority/stage/mapping overhead", "characters"), 1_192),
    }
    for label, (actual, expected) in numeric_limits.items():
        if actual is not None and actual != expected:
            fail(f"{label} must equal {expected}; found {actual}")
    request_body_limit = numeric_limits["JSON request body maximum"][0]
    authorizer_body_limit = numeric_limits["Lambda⑥ Content-Length authorizer maximum"][0]
    response_body_limit = numeric_limits["Prod response body maximum"][0]
    if request_body_limit is not None and authorizer_body_limit is not None and authorizer_body_limit != request_body_limit:
        fail("authorizer body limit differs from FR-013 and TC-037")
    if request_body_limit is not None and response_body_limit is not None and response_body_limit != request_body_limit:
        fail("Prod response body limit differs from the documented JSON body maximum")
    path_limit = numeric_limits["Request path+query maximum"][0]
    url_limit = numeric_limits["Private API URL hard maximum"][0]
    url_overhead = numeric_limits["Reserved authority/stage/mapping overhead"][0]
    header_limit = numeric_limits["Request combined header values maximum"][0]
    header_quota = numeric_limits["Private API combined header values hard quota"][0]
    if path_limit is not None and url_limit is not None and url_overhead is not None and path_limit + url_overhead > url_limit:
        fail("path+query plus reserved authority/stage/mapping overhead exceeds the private API URL quota")
    if header_limit is not None and header_quota is not None and header_limit > header_quota:
        fail("request header-value budget exceeds the private API combined header-value quota")

    fr013_rows = [row for req, row in requirement_rows if req == "FR-013"]
    if len(fr013_rows) != 1:
        fail("expected exactly one FR-013 requirement row")
    elif not all(term in " ".join(fr013_rows[0]) for term in ("2,097,152 bytes", "7,000 characters", "7,500 UTF-8 bytes", "8,000 bytes", "8,192 characters")):
        fail("FR-013 must match the body, path/query, request header, and AWS hard quota values")
    if "2 MiB" not in api:
        fail("Content-Length authorizer cap must remain equivalent to the 2 MiB raw-body contract")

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
    require_text("retry deadline strategy", strategy, ("27秒deadline", "8秒ちょうど", "8秒未満", "HTTPを開始しない"))
    require_text("retry deadline record", " ".join(record_009[3:5]), ("27秒", "8秒未満", "追加HTTP枠なし"))
    require_text("failure classification", record_010[3], ("3xxは`redirect`", "501/505は`unsupportedHttp`"))

    replay_counter_contracts = (
        ("manualReplayAttemptsConsumed", sqs, "manual replay ledger"),
        ("manualReplayAttemptsConsumed", iam, "manual replay IAM"),
        ("manualReplayRoundsConsumed", sqs, "manual replay ledger"),
        ("manualReplayRoundsConsumed", iam, "manual replay IAM"),
        ("manualReplayRoundsConsumed", runbooks, "manual replay runbook"),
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
    replay_section = runbooks.split("## DLQ/Failure Queue再送", 1)[-1].split("\n## ", 1)[0]
    step_pairs = re.findall(r"^(\d+)\. (.+)$", replay_section, re.MULTILINE)
    if [number for number, _ in step_pairs] != [str(number) for number in range(1, 9)]:
        fail("manual replay runbook steps must be unique and ordered 1 through 8")
    steps = dict(step_pairs)
    for step in ("1", "2", "3", "4", "5", "6", "8"):
        content = steps.get(step, "").replace(
            "Invoke・Group解除・failure source削除・main ESM再開をすべて0回", ""
        )
        for effect in ("Groupを解除", "Group解除", "failure sourceを削除", "failure source削除", "main ESMを再開", "main ESM再開"):
            if effect in content:
                fail(f"manual replay branch {step} has premature side effects: {effect}")
    require_text("manual replay quiescence", steps.get("3", ""), (
        "Disabled確認", "30秒以上", "対象Groupの処理lease", "Main queueのin-flight=0",
        "近似値の非ゼロ・取得不能は停止"))
    require_text("manual replay runbook Group round reservation", steps.get("5", ""), (
        "両分岐共通", "manualReplayRoundsConsumed < 3", "round counterを原子的に+1予約",
        "operator actor", "recoveryId", "予約後crashでも枠を戻さない", "すべて0回"))
    require_text("manual replay reservation reuse", steps.get("5", ""), (
        "既存予約は再利用して再加算しない", "別recoveryId", "上書きは拒否"))
    require_text("manual replay Invoke gate", steps.get("6", ""), ("有効な予約", "RESOLVED_NO_REPLAY"))
    require_text("manual replay shared finalization", steps.get("7", ""), (
        "両分岐共通", "同じ予約の所有者だけ", "解除確定と終端記録を照合してから", "最後にmain ESMを再開"))
    require_text("manual replay persistent control row", (ROOT / "docs/design/masking-idempotency.md").read_text(encoding="utf-8"), (
        "manualReplayRoundsConsumed", "新規作成時は数値0", "既存行の欠落は未検証として停止", "recoveryId"))
    require_text("manual replay operator handover", steps.get("8", ""), (
        "交代承認", "旧処理leaseの終了", "recoveryIdと現在の所有者を条件", "消費済みcounterを維持", "旧所有者の続行を拒否"))
    require_text("manual replay protected workflow", iam, (
        "保護された再送workflowの実行Roleとしてのみ発行", "Environmentのデプロイブランチをmainに制限",
        "人間のoperatorに付与しない", "任意DynamoDB式を受け取らず", "ConditionExpressionの使用を強制できない"))
    replay_trust = iam.split("### 手動再送Roleの信頼条件", 1)[-1].split("\n## ", 1)[0]
    require_text("manual replay protected workflow", replay_trust, (
        "token.actions.githubusercontent.com:job_workflow_ref",
        "tiri641/api-mirroring-lab/.github/workflows/dlq-replay.yml@refs/heads/main",
        "token.actions.githubusercontent.com:sub", "token.actions.githubusercontent.com:ref",
        "token.actions.githubusercontent.com:aud", "token.actions.githubusercontent.com:repository_id",
        "token.actions.githubusercontent.com:repository_owner_id", "StringEquals"))
    dlq_operator_rows = [line for line in iam.splitlines() if line.startswith("| DLQ operator |")]
    if len(dlq_operator_rows) != 1:
        fail("IAM design must contain exactly one DLQ operator role row")
    else:
        require_text(
            "manual replay operator IAM Group round reservation",
            dlq_operator_rows[0],
            ("manualReplayRoundsConsumed < 3", "Group release前", "atomic counter increment", "actor/changeId",
             "Main ESM ARN限定", "lambda:GetEventSourceMapping", "lambda:UpdateEventSourceMapping",
             "Main queue ARN限定", "sqs:GetQueueAttributes", "cloudwatch:GetMetricStatistics"),
        )

    for edge in (
        "| Service A ALB SG | Service A task SG | 3000 |",
        "| Prod ALB SG | Prod ECS task SG | 8080 |",
        "| UAT ALB SG | UAT ECS task SG | 8080 |",
    ):
        if edge not in network:
            fail(f"network design is missing ALB target egress: {edge}")
    lambda6_egress_rows = [
        split_table_row(line)
        for line in network.splitlines()
        if line.startswith("| Lambda⑥ |")
    ]
    if len(lambda6_egress_rows) != 1 or lambda6_egress_rows[0][:3] != [
        "Lambda⑥",
        "Common CloudWatch Logs VPCE SG",
        "443",
    ]:
        fail("Lambda⑥ egress must be limited to the CloudWatch Logs endpoint on TCP 443")
    elif not all(term in lambda6_egress_rows[0][3] for term in ("isolated subnet", "NAT/public route", "Prod/UAT")):
        fail("Lambda⑥ egress row must deny NAT/public route and Prod/UAT destinations")

    require_text("TC-030 SQS boundaries", " ".join(record_030 + acceptance_030), ("332 KiB/332 KiB+1", "8 KiB/8 KiB+1", "340 KiB/340 KiB+1", "350 KiB/350 KiB+1"))
    require_text("TC-037 proxy boundaries", " ".join(record_037), ("2 MiB/2 MiB+1", "path+query 7000/7001 characters", "combined header values 7500/7501 UTF-8 bytes", "absolute URL 8192/8193 characters", "Gateway hard-quota header values 8000/8001 bytes", "5 MiB/5 MiB+1"))
    require_text("TC-037 acceptance proxy boundaries", " ".join(acceptance_037), ("2 MiB/2 MiB+1", "path+query 7000/7001 characters", "combined header values 7500/7501 UTF-8 bytes", "absolute URL 8192/8193 characters", "combined header values 8000/8001 bytes"))
    require_text("TC-037 acceptance authorizer isolation", " ".join(acceptance_037), ("Content-Length", "Lambda①", "Prod HTTP", "0回", "chunked", "DNS切替を禁止"))
    require_text("TC-037 record authorizer isolation", " ".join(record_037), ("Content-Length", "Lambda① invokeとProd HTTPが0回", "chunked", "DNS切替を禁止"))
    require_text("TC-015 acceptance authorizer IAM", " ".join(acceptance_015), ("Lambda①〜⑥", "Lambda⑥", "API invoke resource policy限定", "isolated subnet", "CloudWatch Logs VPCE egressだけ", "steady-state EC2 permissionsなし"))
    require_text("TC-015 record authorizer IAM", " ".join(record_015), ("Lambda①〜⑥", "Lambda⑥", "resource-based invoke permission", "isolated subnet", "Logs VPCE only", "steady-state EC2 ENI permissionなし"))

    require_text("Service A trusted freeze source", migration, ("保護されたbase commitのmanifest", "同じcommitのvalidator", "--trusted-manifest", "baseに承認済みmanifestがない場合は失敗"))
    if freeze.get("allowedRuntimeConfigPaths") != ["SERVICE_B_BASE_URL"]:
        fail("Service A freeze exceptions must allow SERVICE_B_BASE_URL only")
    if freeze.get("allowedServiceBOrigins") != ["https://api.example.internal"]:
        fail("freeze manifest origins must be exact HTTPS origins")
    if "SERVICE_B_AUTH_SECRET_ARN" in json.dumps(freeze):
        fail("Service A freeze exceptions must not allow changing the authentication Secret ARN")

    for label, cells in (("acceptance", acceptance_004), ("record", record_004)):
        require_text(f"TC-004 performance {label}", " ".join(cells), ("p50", "p95", "p99", "同期Prod HTTP", "SQS enqueue待ち時間", "300ms", "本文読取完了", "成功応答のp95", "direct baseline p95を引き", "percentileは足さず"))
    require_text("PF-001 strategy measurement", strategy, ("成功応答のp95", "direct baseline p95を引き", "percentileは足さず", "prodHttpDurationMs", "sqsEnqueueDurationMs", "runId", "Logs Insights", "Correlation IDをmetric dimensionにしない"))
    require_text("PF-001 observability fields", retry, ("prodHttpDurationMs", "sqsEnqueueDurationMs", "monotonic clock", "Correlation ID", "p50/p95/p99"))
    require_text("manual replay test strategy", strategy, ("manualReplayAttemptsConsumed", "manualReplayRoundsConsumed", "異なるfailure record", "予約後crash", "ESM Disabled", "in-flight=0", "UAT HTTP 0回"))
    tc017 = table_row(acceptance_rows, "TC-017")
    require_text("TC-017 alarm acceptance", " ".join(tc017), ("0/1 breach", "2/3", "3/3"))
    require_text("TC-021 migration record", " ".join(record_021), ("1秒間隔", "最大連続gap", "失敗数", "auth成功結果", "mirror停止/再開時刻", "停止継続時間"))
    require_text("TC-021 migration test strategy", strategy, ("freeze artifact digest", "1秒間隔", "keep-alive", "認証結果", "mirror停止/再開時刻", "INSYNC", "RFC 3339", "最初の切替先での認証付き成功"))
    for label, cells in (("acceptance", table_row(acceptance_rows, "TC-021")), ("record", record_021)):
        require_text(f"TC-021 {label} timestamps", " ".join(cells), ("INSYNC", "RFC 3339", "最初の切替先での認証付き成功", "最大連続失敗probe数"))
    require_text("migration cutover PoC gate", migration, ("TC-037 PoC合格記録", "失敗・未実施・結果不明ならDNSを変更しない"))

    for label, cells in (("acceptance", acceptance_037), ("record", record_037)):
        require_text(f"TC-037 {label} request event boundary", " ".join(cells), (
            "serialized Lambda request/response envelope 5 MiB/5 MiB+1", "合成event/response fixture",
            "Lambda①に到達した場合にProd前413", "method ARN 1600/1601 bytes", "超過時414"))
        require_text(f"TC-037 {label} response size boundary", " ".join(cells), ("Prod response body 2 MiB/2 MiB+1", "response envelope 5 MiB/5 MiB+1", "bodyなしsanitized 502"))

    strategy_boundaries = "\n".join(line for line in strategy.splitlines() if line.startswith("- TC-037"))
    require_text("TC-037 strategy boundaries", strategy_boundaries, (
        "2 MiB/2 MiB+1", "path+query 7000/7001 characters", "combined header values 7500/7501 UTF-8 bytes",
        "absolute URL 8192/8193 characters", "combined header values 8000/8001 bytes", "method ARN 1600/1601 bytes",
        "超過時414", "Lambda⑥で413", "serialized Lambda request/response envelope 5 MiB/5 MiB+1", "Lambda①/Prod 0回",
        "起動済みLambda①で413、Prod 0回", "超過時bodyなしsanitized 502"))
    for label, source in (("acceptance", " ".join(acceptance_029)), ("record", " ".join(record_029)), ("strategy", strategy)):
        require_text(f"TC-029 {label} recovery continuation", source, (
            "承認付き所有者交代", "同じrecoveryIdの続行では再加算しない", "完了済み副作用の再実行を拒否"))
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
        targets = MD_LINK_RE.findall(text)
        targets.extend(match.group(2) for match in MD_REFERENCE_DEF_RE.finditer(text))
        for target in targets:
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
    if "独立reviewerは同じcandidate SHAを同一review batchで読む" not in readme:
        fail("review freeze procedure missing: same candidate SHA and batch")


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


def check_cost_inputs() -> None:
    estimate = (ROOT / "docs/cost/estimate.md").read_text(encoding="utf-8")
    # The first, pricing-table, and scenario references all denote a full planning month.
    month_hours = re.findall(r"(\d+)時間/月|月額（(\d+)h）|1か月（(\d+)時間）|\| (\d{3,})時間連続 \|", estimate)
    if len(month_hours) != 4 or any(next(filter(None, match)) != "720" for match in month_hours):
        fail("cost hours differ from the 720-hour planning month")
    profile = re.search(r"Common (\d+)、Prod (\d+)、UAT (\d+)、計(\d+) endpoint-AZ", estimate)
    pricing = re.search(
        r"^\| Interface Endpoint \| (\d+) endpoint-AZ × \$([0-9]+(?:\.[0-9]+)?)/h \| \$([0-9]+(?:\.[0-9]+)?) \|$",
        estimate,
        re.MULTILINE,
    )
    adr = (ROOT / "docs/adr/008-lab-cost-profile.md").read_text(encoding="utf-8")
    if profile is None or pricing is None:
        fail("cost endpoint quantities are missing")
        return
    common, prod, uat, total = map(int, profile.groups())
    quantity, hourly_rate, monthly_subtotal = pricing.groups()
    network = (ROOT / "docs/design/network-dns-tls.md").read_text(encoding="utf-8")
    counts = f"Common {common}、Prod {prod}、UAT {uat}"
    if (
        common + prod + uat != total
        or int(quantity) != total
        or f"{counts}の計{total} endpoint-AZ" not in adr
        or f"{counts}、計{total} endpoint-AZ" not in network
    ):
        fail("cost endpoint quantities differ between the profile, pricing table, network, and ADR")
    expected = (total * Decimal(hourly_rate) * 720).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if expected != Decimal(monthly_subtotal):
        fail(f"cost endpoint subtotal differs from quantity × rate × hours; expected ${expected}")


def check_secret_scan_workflow() -> None:
    workflow = (ROOT / ".github/workflows/secret-scan.yml").read_text(encoding="utf-8")
    required = (
        "workflow_dispatch:",
        "schedule:",
        "pull-requests: read",
        "GITLEAKS_ENABLE_COMMENTS: 'false'",
        "GITLEAKS_ENABLE_UPLOAD_ARTIFACT: 'false'",
        "--all --full-history",
        "git --config /repo/.gitleaks.toml --redact",
        "dir --config /repo/.gitleaks.toml --redact",
        "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1",
    )
    for item in required:
        if item not in workflow:
            fail(f"secret-scan workflow missing required setting: {item}")


def main() -> int:
    ERRORS.clear()
    check_tc_documents()
    check_invariant_registry()
    check_pagination_contract()
    check_cross_document_invariants()
    check_markdown()
    check_review_freeze_procedure()
    check_encryption_cost_modes()
    check_cost_inputs()
    check_secret_scan_workflow()
    if ERRORS:
        for error in ERRORS:
            print(f"ERROR: {error}")
        return 1
    print("Phase 0 static checks passed: exact IDs/traceability, numeric and boundary invariants, replay gates, API freeze origin, local Markdown paths/fences, and secret-scan policy. Markdown fragments are not validated.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
