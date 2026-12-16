from __future__ import annotations

import importlib.util
import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent

REQUIRED_FILES = [
    "issue_ai.py",
    "build_issue_startup.py",
    "build_issue_exports.py",
    "build_failure_reporting.py",
    "issue_positions.py",
    "issue_position_config.py",
    "issue_claim_source.py",
    "sync_issue_positions.py",
    "issue_ai_daily.py",
    "bootstrap_issue_ai.py",
    "sync_issue_subcategories.py",
    "configure_issue_ai.py",
    "issue_subcategories.json",
    "ctm_v44_history_safe_mandt800_rejection_filter.py",
    "fetch_all_tickets_fast_with_firebase_MANDT800_REJECTION_FILTER.py",
    "daily_refresh_support.py",
    "dashboard_writes.py",
    "vehicle_summary_publication.py",
    "rebuild_model_series_assets.py",
    "build_analysis_parts_failure_summary.py",
    "delivery_flow_aggregator.py",
    "build_delivery_startup.py",
    "build_delivery_startup.mjs",
    "build_claim_startup.py",
    "build_claim_startup.mjs",
    "refresh_dashboard_snapshots.py",
    "run_pdv_dashboard_update.bat",
    "pdv_dashboard/refresh.py",
    "pdv_dashboard/pdv_scope.py",
    "pdv_dashboard/claim_trend_page.py",
    "pdv_dashboard/claim_trend_snapshot.py",
    "browser-page-cache.js",
    "analysis.html",
    "build_analysis_model_mtm_cache.mjs",
    "tests/startup-cache.test.cjs",
    "infieldpredelivery.html",
    "delivery_flow.html",
    "export_ticket_timeline_segments_2025_2026.py",
    "sync_dashboard_assets_to_firebase.py",
    "build_dashboard_summary_api.py",
    "build_dashboard_startup.py",
    "build_dashboard_startup.mjs",
    "dashboard-panel-calculations.js",
    "publish_dashboard_panel_cache.py",
    "dashboard-render-cache.js",
    "model-cache-assets.mjs",
    "build_parts_classification.mjs",
    "repairs.html",
    "infieldpredelivery.html",
    "claim-trend-ticket-metrics.js",
    "tests/claim-trend.test.cjs",
    "firebase-service-account.json",
    "outputs/parts_classified_meta.json",
    "outputs/analysis_parts_failure_light.json",
    "outputs/analysis_parts_derived_cache.json",
]

REQUIRED_MODULES = [
    ("requests", "requests"),
    ("urllib3", "urllib3"),
    ("pandas", "pandas"),
    ("pyodbc", "pyodbc"),
    ("firebase_admin", "firebase-admin"),
    ("openpyxl", "openpyxl"),
]


def has_module(module_name: str) -> bool:
    return importlib.util.find_spec(module_name) is not None


def node_executable() -> str:
    for env_name in ("NODE_EXE", "CODEX_NODE_PATH"):
        candidate = os.getenv(env_name, "").strip()
        if candidate and Path(candidate).exists():
            return candidate
    return shutil.which("node") or ""


def check_writable_dir(path: Path) -> tuple[bool, str]:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / "_deployment_write_test.tmp"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True, ""
    except Exception as exc:
        return False, str(exc)


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def check_repair_page_contract(failures: list[str]) -> None:
    path = ROOT / "repairs.html"
    if not path.exists():
        return
    text = read_text(path)
    required_snippets = [
        'browser-page-cache.js?v=repairer-name-map-v16',
        'c4c-eligible-sap-po-authoritative-repairer-name-map-v16',
        'ClaimTrendTicketMetrics.unapprovedMonthly(rawTickets)',
        'ClaimTrendTicketMetrics.approvedMonthly(rawTickets)',
        'claimTrendUnapprovedCounts.closedMonthly',
        "repairApprovedPlusUnapprovedTicketTotal",
        "Total tickets QTY (approved+unapproved)",
    ]
    missing = [snippet for snippet in required_snippets if snippet not in text]
    if missing:
        failures.append("repairs.html is missing the latest repeated-repair denominator contract: " + ", ".join(missing))
        print("FAIL repairs.html repeated-repair denominator contract")
    else:
        print("PASS repairs.html repeated-repair denominator contract")


def check_claim_trend_contract(failures: list[str]) -> None:
    path = ROOT / "infieldpredelivery.html"
    if not path.exists():
        return
    text = read_text(path)
    required_snippets = [
        'ClaimTrendTicketMetrics.unapprovedMonthly(RAW_TICKETS)',
        'ClaimTrendTicketMetrics.approvedMonthly(RAW_TICKETS)',
        'id="approvedCreatedOnBtn"',
        'id="unapprovedCreatedOnBtn"',
    ]
    missing = [snippet for snippet in required_snippets if snippet not in text]
    if missing:
        failures.append("infieldpredelivery.html Claim Trend date-basis contract is missing: " + ", ".join(missing))
        print("FAIL Claim Trend date-basis contract")
    else:
        print("PASS Claim Trend date-basis contract")


def check_claim_trend_regressions(failures: list[str]) -> None:
    node = node_executable()
    test_file = ROOT / "tests" / "claim-trend.test.cjs"
    if not node or not test_file.exists():
        failures.append("Claim Trend regression checks require Node.js and tests/claim-trend.test.cjs.")
        return
    try:
        result = subprocess.run(
            [node, "--test", str(test_file), str(ROOT / "tests/startup-cache.test.cjs")], cwd=ROOT, capture_output=True,
            text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        if result.returncode:
            failures.append("Claim Trend regression checks failed: " + result.stdout + result.stderr)
            print("FAIL Claim Trend regression checks")
        else:
            print("PASS Claim Trend and snapshot refresh regression checks")
    except (OSError, subprocess.TimeoutExpired) as exc:
        failures.append(f"Could not run Claim Trend regression checks: {exc}")


def check_repairer_output_consistency(failures: list[str], warnings: list[str]) -> None:
    path = ROOT / "outputs" / "repairers_2026" / "repairers_2026_fast.json"
    if not path.exists():
        warnings.append("repairers_2026_fast.json not found; skipping repairer output consistency check.")
        return
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        failures.append(f"Could not parse repairers_2026_fast.json: {exc}")
        print(f"FAIL repairer output consistency: {exc}")
        return
    summary_total = int((payload.get("summary") or {}).get("total_tickets") or 0)
    state_sum = sum(int((row or {}).get("ticket_count") or 0) for row in payload.get("states") or [])
    if summary_total and state_sum and summary_total != state_sum:
        failures.append(f"Repairer approved-cost total mismatch: summary.total_tickets={summary_total}, states sum={state_sum}.")
        print("FAIL repairer output consistency")
    else:
        print(f"PASS repairer output consistency: approved-cost tickets {summary_total or state_sum}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--core-only', action='store_true', help='Check fetch prerequisites; auxiliary steps are checked when run')
    args = parser.parse_args(argv)
    # Windows scheduled-task logs may use a legacy encoding. Preserve failure
    # diagnostics even when Node's test reporter emits Unicode status symbols.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
    failures: list[str] = []
    warnings: list[str] = []

    print("Deployment readiness check")
    print(f"Root: {ROOT}")
    print(f"Python: {sys.executable}")

    core_files = {
        'ctm_v44_history_safe_mandt800_rejection_filter.py',
        'fetch_all_tickets_fast_with_firebase_MANDT800_REJECTION_FILTER.py',
        'firebase-service-account.json', 'daily_refresh_support.py', 'vehicle_summary_publication.py',
        'dashboard_writes.py',
        'recall_postcodes.py', 'recall_models.py', 'recall_pagination.py', 'sap_material_prices.py',
    }
    for rel_path in sorted(core_files) if args.core_only else REQUIRED_FILES:
        path = ROOT / rel_path
        if path.exists():
            print(f"PASS file: {rel_path}")
        else:
            failures.append(f"Missing required file: {rel_path}")
            print(f"FAIL file: {rel_path}")

    for module_name, package_name in REQUIRED_MODULES:
        if args.core_only and module_name == 'openpyxl':
            continue
        if has_module(module_name):
            print(f"PASS python module: {module_name}")
        else:
            failures.append(f"Missing Python package: {package_name}")
            print(f"FAIL python module: {module_name}")

    node = node_executable() if not args.core_only else 'deferred to auxiliary steps'
    if node:
        print(f"PASS node: {node}")
    else:
        failures.append("Node.js executable not found. Install Node.js or set NODE_EXE.")
        print("FAIL node: not found")

    if has_module("pyodbc"):
        try:
            import pyodbc

            drivers = [str(driver) for driver in pyodbc.drivers()]
            has_hana_driver = any("HDBODBC" in driver.upper() or "HANA" in driver.upper() for driver in drivers)
            if has_hana_driver:
                print("PASS ODBC: SAP HANA driver found")
            else:
                failures.append("SAP HANA ODBC driver was not found in pyodbc.drivers(). Install SAP HANA client/driver.")
                print("FAIL ODBC: SAP HANA driver not found")
        except Exception as exc:
            failures.append(f"Could not inspect ODBC drivers: {exc}")
            print(f"FAIL ODBC: {exc}")

    if not args.core_only:
        check_repair_page_contract(failures)
        check_claim_trend_contract(failures)
        check_claim_trend_regressions(failures)
        check_repairer_output_consistency(failures, warnings)

    # Top10 is a required page; a skipped update must not be reported as success.
    try:
        if not args.core_only:
            from issue_position_config import load_position_config
            load_position_config(os.getenv('FIREBASE_SA_PATH', str(ROOT / 'firebase-service-account.json')))
            print("PASS Issue Position credentials (direct grouping; no enable flag or AI)")
    except Exception as exc:
        from issue_ai import IssueAIError
        detail = str(exc) if isinstance(exc, IssueAIError) else type(exc).__name__
        failures.append("Issue Position configuration check failed: " + detail +
                        " Run sync_issue_positions.py --check-config for diagnosis.")

    for rel_dir in (("logs",) if args.core_only else ("logs", "outputs", "generated_exports")):
        ok, err = check_writable_dir(ROOT / rel_dir)
        if ok:
            print(f"PASS writable: {rel_dir}")
        else:
            failures.append(f"Directory is not writable: {rel_dir} ({err})")
            print(f"FAIL writable: {rel_dir}")

    firebase_key = ROOT / "firebase-service-account.json"
    if firebase_key.exists() and firebase_key.stat().st_size < 100:
        warnings.append("firebase-service-account.json exists but looks unusually small.")

    if warnings:
        print("")
        print("Warnings:")
        for item in warnings:
            print(f"  WARN {item}")

    if failures:
        print("")
        print("Readiness check failed:")
        for item in failures:
            print(f"  FAIL {item}")
        return 1

    print("")
    print("Readiness check passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
