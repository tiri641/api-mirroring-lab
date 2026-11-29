#!/usr/bin/env python3
"""Static cross-document checks for the Phase 0 design snapshot."""

from __future__ import annotations

import re
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parents[2]
TC_RE = re.compile(r"TC-\d{3}")
REQ_RE = re.compile(r"(?:FR|AV|PF|SE|OP|CO|MG|CT|QA)-\d{3}")
ROW_RE = re.compile(r"^\|\s*(TC-\d{3})\s*\|")
MD_LINK_RE = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
ERRORS: list[str] = []


def fail(message: str) -> None:
    ERRORS.append(message)


def table_rows(path: Path) -> list[tuple[str, list[str]]]:
    rows: list[tuple[str, list[str]]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        match = ROW_RE.match(line)
        if match:
            cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
            rows.append((match.group(1), cells))
    return rows


def check_tc_documents() -> None:
    acceptance = ROOT / "docs/testing/acceptance-tests.md"
    records = ROOT / "docs/testing/test-case-records.md"
    traceability = ROOT / "docs/requirements/traceability.md"
    requirements = ROOT / "docs/requirements/requirements.md"

    acceptance_rows = table_rows(acceptance)
    record_rows = table_rows(records)
    acceptance_map: dict[str, set[str]] = {}
    record_map: dict[str, set[str]] = {}

    for tc, cells in acceptance_rows:
        if len(cells) < 5:
            fail(f"{acceptance.relative_to(ROOT)}: malformed {tc} row")
            continue
        if tc in acceptance_map:
            fail(f"duplicate {tc} in acceptance ledger")
        acceptance_map[tc] = set(REQ_RE.findall(cells[2]))
        if cells[3] != "未実施":
            fail(f"{tc} acceptance status must remain 未実施 in Phase 0")

    for tc, cells in record_rows:
        if len(cells) < 9:
            fail(f"{records.relative_to(ROOT)}: malformed {tc} row")
            continue
        if tc in record_map:
            fail(f"duplicate {tc} in individual test records")
        record_map[tc] = set(REQ_RE.findall(cells[1]))
        if cells[6] != "未実施":
            fail(f"{tc} record status must remain 未実施 in Phase 0")

    expected_tcs = {f"TC-{n:03d}" for n in range(1, 38)}
    for label, mapping in (("acceptance ledger", acceptance_map), ("individual records", record_map)):
        actual = set(mapping)
        if actual != expected_tcs:
            fail(
                f"{label} TC set mismatch: missing={sorted(expected_tcs - actual)}, "
                f"unexpected={sorted(actual - expected_tcs)}"
            )

    trace_lines = traceability.read_text(encoding="utf-8").splitlines()
    trace_req_map: dict[str, set[str]] = {}
    for line in trace_lines:
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) < 3 or not REQ_RE.fullmatch(cells[0]):
            continue
        req = cells[0]
        if req in trace_req_map:
            fail(f"duplicate requirement {req} in traceability table")
        trace_req_map[req] = set(TC_RE.findall(cells[2]))

    requirement_ids = {
        match.group(1)
        for line in requirements.read_text(encoding="utf-8").splitlines()
        if (match := re.match(r"^\|\s*((?:FR|AV|PF|SE|OP|CO|MG|CT|QA)-\d{3})\s*\|", line))
    }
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
    if "TC-001〜TC-037" not in plan:
        fail("Phase 9 gate must include TC-001〜TC-037")


def check_cross_document_invariants() -> None:
    api = (ROOT / "docs/design/api-proxy.md").read_text(encoding="utf-8")
    sqs = (ROOT / "docs/design/sqs-message.md").read_text(encoding="utf-8")
    retry = (ROOT / "docs/design/retry-observability.md").read_text(encoding="utf-8")
    iam = (ROOT / "docs/design/iam-security.md").read_text(encoding="utf-8")
    network = (ROOT / "docs/design/network-dns-tls.md").read_text(encoding="utf-8")
    requirements = (ROOT / "docs/requirements/requirements.md").read_text(encoding="utf-8")
    acceptance = (ROOT / "docs/testing/acceptance-tests.md").read_text(encoding="utf-8")
    records = (ROOT / "docs/testing/test-case-records.md").read_text(encoding="utf-8")
    strategy = (ROOT / "docs/testing/test-strategy.md").read_text(encoding="utf-8")
    freeze = (ROOT / "docs/testing/service-a-freeze.template.json").read_text(encoding="utf-8")
    cost = (ROOT / "docs/cost/estimate.md").read_text(encoding="utf-8")

    for label, text in (("API proxy", api), ("SQS contract", sqs), ("requirements", requirements)):
        if "350 KiB" not in text and "350 * 1024" not in text:
            fail(f"{label} does not enforce the shared 350 KiB masked-message limit")
    if "400 KB" not in retry and "400 KiB" not in retry and "400 * 1024" not in retry:
        fail("retry design does not constrain failure-record items to the DynamoDB 400 KB limit")
    if "httpAttemptSlotsConsumed" not in retry or "httpAttemptSlotsConsumed" not in records:
        fail("cumulative HTTP-attempt slots must be persisted and covered by an acceptance record")
    if "httpAttemptSlotsConsumed" not in requirements or "httpAttemptSlotsConsumed" not in strategy:
        fail("retry slot contract must reach requirements and test strategy")
    for tc in ("TC-009", "TC-010"):
        row = next((line for line in records.splitlines() if line.startswith(f"| {tc} ")), "")
        if "4" not in row or "再配信" not in row:
            fail(f"{tc} must verify the cumulative retry cap across SQS redelivery")

    lambda4 = next((line for line in iam.splitlines() if line.startswith("| Lambda④")), "")
    for token in ("ROUTE53", "AppConfig Data Plane", "uatForwardingEnabled"):
        if token not in lambda4:
            fail(f"Lambda④ IAM contract is missing required replay gate: {token}")

    for edge in (
        "| Service A ALB SG | Service A task SG | 3000 |",
        "| Prod ALB SG | Prod ECS task SG | 8080 |",
        "| UAT ALB SG | UAT ECS task SG | 8080 |",
    ):
        if edge not in network:
            fail(f"network design is missing ALB target egress: {edge}")

    if "2 MiB" not in api or "5 MiB" not in api:
        fail("API proxy limits must include a 2 MiB raw-body cap and a 5 MiB serialized-event cap")
    tc037 = next((line for line in records.splitlines() if line.startswith("| TC-037")), "")
    if "escape" not in tc037.lower() or "2 MiB" not in tc037:
        fail("TC-037 must cover JSON escaping at the 2 MiB request boundary")

    if "SERVICE_B_AUTH_SECRET_ARN" in freeze:
        fail("Service A freeze exceptions must not allow changing the authentication Secret ARN")

    tc004 = next((line for line in acceptance.splitlines() if line.startswith("| TC-004")), "")
    for scenario in ("mirror有効", "UAT遅延", "queue滞留"):
        if scenario not in tc004:
            fail(f"TC-004 does not measure production performance under {scenario}")
    tc017 = next((line for line in acceptance.splitlines() if line.startswith("| TC-017")), "")
    for token in ("0/1 breach", "2/3", "3/3"):
        if token not in tc017:
            fail(f"TC-017 must state unambiguous 3-period alarm outcomes: {token}")
    tc021 = next((line for line in records.splitlines() if line.startswith("| TC-021")), "")
    for token in ("1秒間隔", "最大連続gap", "失敗数"):
        if token not in tc021:
            fail(f"TC-021 does not measure planned interruption: {token}")

    if "AWS管理キーを標準とし、Customer managed KMS keyは採用しない" not in cost:
        fail("cost estimate must state the encryption-key pricing assumption")
    if "Gitleaks workflow" not in (ROOT / "docs/reviews/pr-1-review.md").read_text(encoding="utf-8"):
        fail("review record must distinguish secret-scan workflow presence from execution evidence")


def check_markdown() -> None:
    candidates = [ROOT / "AGENTS.md", ROOT / "README.md"]
    candidates.extend((ROOT / "docs").rglob("*.md"))
    candidates.extend((ROOT / ".github/agents").glob("*.md"))
    for path in sorted(set(candidates)):
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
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
                fail(f"broken local Markdown link: {path.relative_to(ROOT)} -> {target}")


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
    check_tc_documents()
    check_cross_document_invariants()
    check_markdown()
    check_secret_scan_workflow()
    if ERRORS:
        for error in ERRORS:
            print(f"ERROR: {error}")
        return 1
    print("Phase 0 static checks passed: 37 TC rows, requirement coverage, design invariants, local Markdown links/fences, secret-scan policy.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
