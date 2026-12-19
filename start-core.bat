@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0"
set "CHECK_ONLY="
if /i "%~1"=="--check" set "CHECK_ONLY=1"

if not exist "mihomo.exe" (
  echo Missing mihomo.exe. Extract the complete portable ZIP first.
  goto fail
)
if not exist "metacubexd.tgz" (
  echo Missing metacubexd.tgz. Extract the complete portable ZIP first.
  goto fail
)
if not exist "config.yaml" (
  echo Missing config.yaml. Put your Clash/Mihomo YAML next to this BAT and name it config.yaml.
  echo For a direct-only TUN example, see config.tun.example.yaml.
  goto fail
)

rem Use the pinned dashboard archive, not a website. This hash is checked once per launch.
powershell.exe -NoProfile -NonInteractive -Command "$ErrorActionPreference = 'Stop'; $s = [Security.Cryptography.SHA256]::Create(); try { $h = [BitConverter]::ToString($s.ComputeHash([IO.File]::ReadAllBytes('metacubexd.tgz'))).Replace('-',''); if ($h -ne 'feeae9a2fbd9fe63cb7ce9aafc009e4ddfc2fb51fedbb552848d827c4caec565') { exit 1 } } finally { $s.Dispose() }"
if errorlevel 1 (
  echo Dashboard archive verification failed.
  goto fail
)
set "PANEL_DIR=panel-v1.280.2"
if not exist "%PANEL_DIR%\index.html" (
  if not exist "%PANEL_DIR%" mkdir "%PANEL_DIR%"
  "%SystemRoot%\System32\tar.exe" -xzf "metacubexd.tgz" -C "%PANEL_DIR%"
  if errorlevel 1 goto fail
)
if not exist "%PANEL_DIR%\index.html" goto fail

rem Normal executable launch. No external UI endpoint, UAC helper, or policy changes.
set "CLASH_OVERRIDE_SECRET="
for /f "delims=" %%S in ('powershell.exe -NoProfile -NonInteractive -Command "$b = [byte[]]::new(24); $r = [Security.Cryptography.RandomNumberGenerator]::Create(); try { $r.GetBytes($b) } finally { $r.Dispose() }; [BitConverter]::ToString($b).Replace('-','').ToLowerInvariant()"') do set "CLASH_OVERRIDE_SECRET=%%S"
if not defined CLASH_OVERRIDE_SECRET goto fail

".\mihomo.exe" -t -d "." -f "config.yaml" -ext-ctl "127.0.0.1:9090" -ext-ui "%PANEL_DIR%"
if errorlevel 1 goto fail
if defined CHECK_ONLY exit /b 0

rem Warn about conflicts. Readiness still requires this core's unique secret.
powershell.exe -NoProfile -NonInteractive -Command "try { $l = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback,9090); $l.Start(); $l.Stop() } catch { exit 1 }"
if errorlevel 1 (
  echo API port 9090 is busy. Stop the other core before starting this one.
  goto fail
)
echo Dashboard: http://127.0.0.1:9090/ui/
echo Dashboard API key: %CLASH_OVERRIDE_SECRET%
echo Use Ctrl+C in this window to stop the core.
start "" /b powershell.exe -NoProfile -NonInteractive -Command "for ($i=0; $i -lt 20; $i++) { try { $r = [Net.WebRequest]::Create('http://127.0.0.1:9090/version'); $r.Proxy = $null; $r.Timeout = 1200; $r.Headers['Authorization'] = 'Bearer ' + $env:CLASH_OVERRIDE_SECRET; $response = $r.GetResponse(); try { if ([int]$response.StatusCode -eq 200) { $browser=[Diagnostics.ProcessStartInfo]::new('http://127.0.0.1:9090/ui/'); $browser.UseShellExecute=$true; [Diagnostics.Process]::Start($browser) | Out-Null; exit 0 } } finally { $response.Dispose() } } catch {}; [Threading.Thread]::Sleep(500) }; [Console]::WriteLine('Core not ready. See its console output.')"
".\mihomo.exe" -d "." -f "config.yaml" -ext-ctl "127.0.0.1:9090" -ext-ui "%PANEL_DIR%"
if errorlevel 1 goto fail
exit /b 0

:fail
echo Startup failed. Check the message above and leave Windows protection enabled.
if not defined CHECK_ONLY pause
exit /b 1
