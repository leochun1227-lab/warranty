"""Package the daily-speed calculation for Planning without credentials or data."""
import hashlib
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parent
FILES = (
    "index.html", "dashboard-overview.css", "dashboard-render-cache.js", "dashboard-panel-calculations.js",
    "build_dashboard_startup.mjs", "build_dashboard_startup.py",
    "publish_dashboard_panel_cache.py",
)


def build_package():
    manifest = {"files": {name: {
        "content": (ROOT / name).read_text(encoding="utf-8-sig"),
        "replace_existing": True,
    } for name in FILES}}
    raw = json.dumps(manifest, ensure_ascii=False).encode("utf-8")
    installer = (ROOT / "install_daily_resilience_update.py").read_text(encoding="utf-8")
    installer = installer.replace("\ndef prepare(root, manifest):", "\nREPLACEABLE = " + repr(set(FILES)) + "\n\ndef prepare(root, manifest):")
    installer = installer.replace(
        "    planned = prepare(root, manifest)",
        "    core = root / 'ctm_v44_history_safe_mandt800_rejection_filter.py'\n"
        "    if not core.is_file() or 'publish_dashboard_startup(' not in core.read_text(encoding='utf-8-sig'):\n"
        "        raise ValueError('Daily dashboard publication hook is missing; no files changed')\n"
        "    for name in ('rebuild_model_series_assets.py', 'sync_dashboard_assets_to_firebase.py'):\n"
        "        if not (root / name).is_file():\n"
        "            raise ValueError('Missing existing daily dependency: ' + name)\n"
        "    planned = prepare(root, manifest)",
    )
    compile(installer, "install_dashboard_speed_update.py", "exec")
    launcher = r'''@echo off
setlocal
cd /d "%~dp0"
set "DASHBOARD_TARGET=%~dp0.."
if not exist "%DASHBOARD_TARGET%\run_daily_5pm_mandt800_rejection_filter.bat" (
  echo Extract dashboard-daily-speed-update INSIDE the existing warranty-main folder.
  pause
  exit /b 1
)
echo Install only when the daily refresh is not running.
python "%~dp0install_dashboard_speed_update.py" --warranty-root "%DASHBOARD_TARGET%"
if errorlevel 1 (
  echo Installation failed. Review the message above.
  pause
  exit /b 1
)
pushd "%DASHBOARD_TARGET%"
python publish_dashboard_panel_cache.py --publish
set "DASHBOARD_RESULT=%ERRORLEVEL%"
popd
if "%DASHBOARD_RESULT%"=="0" echo SUCCESS: daily-speed cache updated. Future daily runs will refresh it automatically.
if not "%DASHBOARD_RESULT%"=="0" echo Code installed; cache refresh failed. Review the error and retry after the daily job finishes.
pause
exit /b %DASHBOARD_RESULT%
'''
    destination = ROOT / "dist/dashboard-daily-speed-update.zip"
    destination.parent.mkdir(exist_ok=True)
    with ZipFile(destination, "w", ZIP_DEFLATED) as archive:
        prefix = "dashboard-daily-speed-update/"
        archive.writestr(prefix + "code_changes.json", raw)
        archive.writestr(prefix + "code_changes.sha256", hashlib.sha256(raw).hexdigest())
        archive.writestr(prefix + "install_dashboard_speed_update.py", installer)
        archive.writestr(prefix + "INSTALL_AND_REFRESH.bat", launcher.replace("\n", "\r\n"))
        archive.writestr(prefix + "README.txt",
            "Extract this folder INSIDE Planning's existing warranty-main folder.\n"
            "When the daily refresh is not running, double-click INSTALL_AND_REFRESH.bat.\n"
            "This backs up and updates only the dashboard calculation files, then publishes the current Firebase panel cache.\n"
            "It does not fetch SAP/C4C again or change credentials, source tickets, or the scheduled task.\n"
            "The existing daily analytics publication will refresh teamPanelCacheV5 on every subsequent successful run.\n"
            "Daily speed uses calendar days through the source-data cutoff and all calendar days in the previous month.\n")
    return destination


if __name__ == "__main__":
    print(build_package())
