from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import firebase_admin
from firebase_admin import credentials, db


ROOT = Path(__file__).resolve().parent
DEFAULT_DB_URL = os.getenv(
    "FIREBASE_DB_URL",
    "https://snowy-hr-report-default-rtdb.asia-southeast1.firebasedatabase.app",
)
DEFAULT_SA_PATH = os.getenv("FIREBASE_SA_PATH", str(ROOT / "firebase-service-account.json"))
DEFAULT_MONITOR_ROOT = os.getenv("MONITOR_ROOT", "ctmTicketStatusMonitorV44")


ASSETS = {
    "timeline/summaryLatest": ROOT / "generated_exports" / "ticket_timeline_summary.json",
    "timeline/summary2026": ROOT / "generated_exports" / "ticket_timeline_summary_2026.json",
    "timeline/completion2026": ROOT / "generated_exports" / "ticket_timeline_completion_analytics_2026.json",
    "modelSeries/partsFailureSummary": ROOT / "outputs" / "analysis_parts_failure_light.json",
    "modelSeries/partsDerivedCache": ROOT / "outputs" / "analysis_parts_derived_cache.json",
    "modelSeries/partsFastView/index": ROOT / "outputs" / "parts_fast_view_payload" / "index.json",
    "modelSeries/partsTop10Export/index": ROOT / "outputs" / "parts_top10_export_payload" / "index.json",
    "modelSeries/modelMtmCache": ROOT / "outputs" / "analysis_model_mtm_cache.json",
    "modelSeries/modelMtmSummary": ROOT / "outputs" / "analysis_model_mtm_summary.json",
    "repairers/fast": ROOT / "outputs" / "repairers_2026" / "repairers_2026_fast.json",
    "repairers/light": ROOT / "outputs" / "repairers_2026" / "repairers_2026_light.json",
}

PARTS_TOP10_EXPORT_GROUPS = ROOT / "outputs" / "parts_top10_export_payload" / "groups"
PARTS_FAST_VIEW_GROUPS = ROOT / "outputs" / "parts_fast_view_payload" / "groups"


def clean(value: Any) -> str:
    return "" if value is None else str(value).strip()


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def firebase_safe_key(value: Any, fallback: str = "blank") -> str:
    text = clean(value) or fallback
    replacements = {
        ".": "\uff0e",
        "$": "\uff04",
        "#": "\uff03",
        "[": "\uff3b",
        "]": "\uff3d",
        "/": "\uff0f",
    }
    return "".join(replacements.get(ch, ch) for ch in text)


def firebase_safe_json(value: Any) -> Any:
    if isinstance(value, dict):
        out = {}
        used = set()
        for raw_key, raw_val in value.items():
            key = firebase_safe_key(raw_key)
            base = key
            i = 2
            while key in used:
                key = f"{base}_{i}"
                i += 1
            used.add(key)
            out[key] = firebase_safe_json(raw_val)
        return out
    if isinstance(value, list):
        return [firebase_safe_json(item) for item in value]
    return value


def init_firebase(db_url: str, sa_path: str) -> None:
    if firebase_admin._apps:
        return
    if not Path(sa_path).exists():
        raise SystemExit(f"Firebase service account not found: {sa_path}")
    firebase_admin.initialize_app(credentials.Certificate(sa_path), {"databaseURL": db_url})


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--firebase-db-url", default=DEFAULT_DB_URL)
    parser.add_argument("--firebase-sa-path", default=DEFAULT_SA_PATH)
    parser.add_argument("--monitor-root", default=DEFAULT_MONITOR_ROOT)
    parser.add_argument(
        "--only-parts-top10-export",
        action="store_true",
        help="Only upload prebuilt Top 10 parts export index/groups.",
    )
    parser.add_argument(
        "--only-parts-fast-view",
        action="store_true",
        help="Only upload the prebuilt Top 10 parts fast-view index/groups.",
    )
    return parser.parse_args()


def upload_json_tree(base_ref: Any, asset_key: str, root_dir: Path) -> dict[str, Any]:
    info: dict[str, Any] = {"key": asset_key, "path": root_dir.relative_to(ROOT).as_posix()}
    if not root_dir.exists():
        info.update({"ok": False, "reason": "missing"})
        return info

    files = sorted(root_dir.rglob("*.json"))
    target_ref = base_ref.child(asset_key)
    total_bytes = 0
    uploaded = 0
    for path in files:
        rel = path.relative_to(root_dir).with_suffix("").as_posix()
        payload = firebase_safe_json(load_json(path))
        target_ref.child(rel).set(payload)
        uploaded += 1
        total_bytes += path.stat().st_size

    info.update({
        "ok": True,
        "files": uploaded,
        "bytes": total_bytes,
        "uploadedAt": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
    })
    return info


def main() -> int:
    args = parse_args()
    monitor_root = clean(args.monitor_root) or DEFAULT_MONITOR_ROOT
    init_firebase(clean(args.firebase_db_url) or DEFAULT_DB_URL, clean(args.firebase_sa_path) or DEFAULT_SA_PATH)

    base_ref = db.reference(f"{monitor_root}/analytics/pageAssets")
    uploaded = []
    if args.only_parts_top10_export and args.only_parts_fast_view:
        raise SystemExit("Use only one --only-* upload mode at a time.")
    if args.only_parts_top10_export:
        assets = {"modelSeries/partsTop10Export/index": ASSETS["modelSeries/partsTop10Export/index"]}
    elif args.only_parts_fast_view:
        assets = {"modelSeries/partsFastView/index": ASSETS["modelSeries/partsFastView/index"]}
    else:
        assets = ASSETS
    for asset_key, path in assets.items():
        info = {"key": asset_key}
        if not path.exists():
            if asset_key == "modelSeries/modelMtmSummary":
                raise FileNotFoundError(f"Required model summary was not built: {path}")
            info.update({"ok": False, "reason": "missing", "path": str(path)})
            uploaded.append(info)
            continue
        payload = firebase_safe_json(load_json(path))
        if asset_key == "modelSeries/modelMtmSummary":
            publish_model_snapshot(base_ref, payload)
        elif asset_key == "modelSeries/modelMtmCache":
            from dashboard_writes import write_children
            write_children(base_ref.child("modelSeries"), {"modelMtmCache": payload})
        else:
            base_ref.child(asset_key).set(payload)
        info.update({
            "ok": True,
            "path": path.relative_to(ROOT).as_posix(),
            "bytes": path.stat().st_size,
            "uploadedAt": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        })
        uploaded.append(info)

    if args.only_parts_top10_export or not args.only_parts_fast_view:
        uploaded.append(upload_json_tree(base_ref, "modelSeries/partsTop10Export/groups", PARTS_TOP10_EXPORT_GROUPS))
    if args.only_parts_fast_view or not args.only_parts_top10_export:
        uploaded.append(upload_json_tree(base_ref, "modelSeries/partsFastView/groups", PARTS_FAST_VIEW_GROUPS))

    generated_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    meta = {
        "generatedAt": generated_at,
        "source": "sync_dashboard_assets_to_firebase.py",
        "assets": uploaded,
    }
    if args.only_parts_top10_export:
        meta_key = "partsTop10ExportMeta"
    elif args.only_parts_fast_view:
        meta_key = "partsFastViewMeta"
    else:
        meta_key = "meta"
    base_ref.child(meta_key).set(meta)
    if args.only_parts_top10_export:
        db.reference(f"{monitor_root}/analytics/meta").update({
            "partsTop10ExportSyncedAt": generated_at,
        })
    elif args.only_parts_fast_view:
        db.reference(f"{monitor_root}/analytics/meta").update({
            "partsFastViewSyncedAt": generated_at,
        })
    else:
        db.reference(f"{monitor_root}/analytics/meta").update({
            "generatedAt": generated_at,
            "pageAssetsSyncedAt": generated_at,
        })
        from build_dashboard_summary_api import publish_summary
        publish_summary(db.reference(f"{monitor_root}/analytics"))
        print("Refreshed analytics/dashboardSummary")
    print(f"Synced dashboard page assets to {monitor_root}/analytics/pageAssets")
    for info in uploaded:
        print(f"- {info.get('key')}: {'ok' if info.get('ok') else info.get('reason')}")
    return 0


def publish_model_snapshot(base_ref: Any, summary: dict, *, output_dir: Path | None = None,
                           validate_source=None) -> None:
    """Publish immutable export details first, then atomically switch the summary.

    Retain old content-addressed details so already-open pages can still export
    the snapshot they are displaying during the next daily rebuild.
    """
    import hashlib
    paths = {}
    for period in summary["periods"].values():
        for scope in period["scopes"].values():
            key = scope["detailKey"]
            if len(key) != 64 or any(c not in "0123456789abcdef" for c in key):
                raise ValueError("Invalid model detail key")
            path = (output_dir or ROOT / "outputs") / "model_mtm_details" / f"{key}.json"
            if hashlib.sha256(path.read_bytes()).hexdigest() != key:
                raise ValueError(f"Model detail integrity check failed: {key}")
            paths[key] = path
    for key, path in paths.items():
        base_ref.child(f"modelSeries/modelMtmDetails/{key}").set(firebase_safe_json(load_json(path)))
    if validate_source is not None:
        validate_source()
    base_ref.child("modelSeries/modelMtmSummary").set(summary)


if __name__ == "__main__":
    raise SystemExit(main())
