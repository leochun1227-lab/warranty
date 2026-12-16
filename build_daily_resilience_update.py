"""Package only code changes; never include machine credentials or generated data."""
import difflib
import hashlib
import json
from pathlib import Path
import subprocess
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parent
FILES = (
    'fetch_all_tickets_fast_with_firebase_MANDT800_REJECTION_FILTER.py',
    'ctm_v44_history_safe_mandt800_rejection_filter.py',
    'export_vehicle_failure_timing_2025_2026.py', 'check_deployment_readiness.py',
    'run_daily_5pm_mandt800_rejection_filter.bat',
    'pdv_dashboard/refresh.py', 'pdv_dashboard/claim_trend_snapshot.py',
    'pdv_dashboard/claim_trend_page.py',
    'sync_issue_positions.py', 'sync_dashboard_assets_to_firebase.py',
)
HELPERS = ('daily_refresh_support.py', 'vehicle_summary_publication.py', 'dashboard_writes.py')
REPLACEABLE = {'pdv_dashboard/refresh.py', 'pdv_dashboard/claim_trend_snapshot.py',
               'pdv_dashboard/claim_trend_page.py', 'pdv_dashboard/pdv_scope.py'}


# Compare against the deployed code from before the oversized-write fix.
# HEAD already contains the fix and would produce an empty patch.
PRE_WRITE_FIX = '4fa800de9ec733484d26d4318c053ed34a18a955'
WRITE_TARGETS = ('ctm_v44_history_safe_mandt800_rejection_filter.py',
                 'sync_dashboard_assets_to_firebase.py')


def build_manifest(*, base='HEAD', targets=FILES, helpers=HELPERS, replaceable=REPLACEABLE):
    files = {}
    for name in targets:
        if name in replaceable:
            continue
        before = subprocess.check_output(['git', 'show', base + ':' + name], cwd=ROOT).decode('utf-8-sig').replace('\r\n', '\n').splitlines(keepends=True)
        after = (ROOT / name).read_text(encoding='utf-8-sig').splitlines(keepends=True)
        changes = []
        for group in difflib.SequenceMatcher(None, before, after, autojunk=False).get_grouped_opcodes(3):
            old = ''.join(before[group[0][1]:group[-1][2]])
            new = ''.join(after[group[0][3]:group[-1][4]])
            # Defensive check: source configuration must never become package content.
            if any(token in old + new for token in ('PWD=', 'C4C_PASSWORD", "', 'C4C_USERNAME", "')):
                raise ValueError('Patch touches private configuration: ' + name)
            changes.append({'before': old, 'after': new})
        files[name] = {'changes': changes}
    for name in set(helpers) | replaceable:
        files[name] = {'content': (ROOT/name).read_text(encoding='utf-8-sig'), 'replace_existing': True}
    return {'files': files}


def dashboard_manifest():
    manifest = build_manifest(base=PRE_WRITE_FIX, targets=WRITE_TARGETS,
                              helpers=('dashboard_writes.py',), replaceable=set())
    for name in WRITE_TARGETS:
        if not any('from dashboard_writes import' in change['after']
                   for change in manifest['files'][name]['changes']):
            raise ValueError('Missing dashboard write fix: ' + name)
    return manifest


def main():
    manifest = json.dumps(dashboard_manifest(), ensure_ascii=False, indent=2).encode('utf-8')
    destination = ROOT / 'dist/dashboard-fix-v4.zip'
    destination.parent.mkdir(exist_ok=True)
    launcher = '''@echo off
setlocal
cd /d "%~dp0"
set "TARGET=%~dp0.."
if not exist "%TARGET%\\run_daily_5pm_mandt800_rejection_filter.bat" (
  echo Extract the dashboard-fix-v4 folder INSIDE your existing warranty-main folder.
  pause
  exit /b 1
)
echo Installing Dashboard Fix V4. This does not run a daily update.
set "PYTHON_CMD=python"
python --version >nul 2>&1
if errorlevel 1 set "PYTHON_CMD=py -3"
%PYTHON_CMD% "%~dp0install_daily_resilience_update.py" --warranty-root "%TARGET%"
if errorlevel 1 (
  echo Repair not installed. Keep the error message above.
  pause
  exit /b 1
)
echo PASS: Dashboard Fix V4 installed.
pause
exit /b 0
'''
    with ZipFile(destination, 'w', ZIP_DEFLATED) as archive:
        prefix = 'dashboard-fix-v4/'
        archive.writestr(prefix+'code_changes.json', manifest)
        archive.writestr(prefix+'code_changes.sha256', hashlib.sha256(manifest).hexdigest())
        archive.write(ROOT/'install_daily_resilience_update.py', prefix+'install_daily_resilience_update.py')
        archive.writestr(prefix+'INSTALL_ONLY.bat', launcher.replace('\n','\r\n'))
        archive.writestr(prefix+'README.txt', 'Extract dashboard-fix-v4 inside the existing warranty-main folder.\nWhen the daily task is idle, double-click INSTALL_ONLY.bat. V3 is not required.\nThe installer checks the two dashboard writers, adds dashboard_writes.py and backs up originals in logs.\nPlanning readiness checks, scheduled tasks, credentials and data are left in place.\n')
    print(destination)


if __name__ == '__main__':
    main()
