# Builds the standalone Plaso Studio executable.
#
#   powershell -ExecutionPolicy Bypass -File .\build.ps1
#
# Output:
#   release\PlasoStudio.exe          ONE file to hand out. Double-click to run on any
#                                    Windows 10/11 x64 machine - no Python, no install,
#                                    no admin rights. First start unpacks once to
#                                    %LOCALAPPDATA%\PlasoStudio\runtime\<build id>.
#   release\PlasoStudio-portable.zip The same application as a plain folder (for USB
#                                    sticks / forensic workstations without %LOCALAPPDATA%).
#
# Only the build machine needs Python 3.13 and Internet access for pip.
#
#   -PythonExe <path>  create the build venv with this interpreter (default: py -3.13)
#   -Test              after packaging, unpack the single-file exe and run tests\smoke_test.py on it
#   -SkipInstall       reuse the existing .venv as is
#   -SkipPyInstaller   reuse the existing PyInstaller output (packaging only)
param(
    [string]$Python = "3.13",
    [string]$PythonExe = "",
    [switch]$Test,
    [switch]$SkipInstall,
    [switch]$SkipPyInstaller
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root
$venv = Join-Path $root ".venv"
$py = Join-Path $venv "Scripts\python.exe"
$pk = Join-Path $root "packaging"
$work = Join-Path $pk "build"
$dist = Join-Path $work "dist"
$release = Join-Path $root "release"

function Step($t) { Write-Host "`n== $t" -ForegroundColor Cyan }

Step "Build environment"
if (-not (Test-Path $py)) {
    if ($PythonExe) { & $PythonExe -m venv $venv } else { & py "-$Python" -m venv $venv }
    if ($LASTEXITCODE -ne 0) { throw "Could not create a Python $Python virtual environment (pass -PythonExe or install the py launcher)" }
}
if (-not $SkipInstall) {
    & $py -m pip install --upgrade pip --quiet
    # constraints.txt pins every package to the versions this build was tested with
    & $py -m pip install -r requirements.txt -r requirements-optional.txt "pyinstaller>=6.10" `
        -c (Join-Path $root "packaging\constraints.txt") --quiet
    if ($LASTEXITCODE -ne 0) { throw "pip install failed" }
}
$env:PLASO_STUDIO_HOME = Join-Path $work "selftest_home_src"
& $py plaso_studio.py --self-test
$code = $LASTEXITCODE
Remove-Item Env:PLASO_STUDIO_HOME
if ($code -ne 0) { throw "Self-test of the source tree failed" }

Step "Assets (icon, version info)"
& $py (Join-Path $pk "make_assets.py")
if ($LASTEXITCODE -ne 0) { throw "Asset generation failed" }

if (-not $SkipPyInstaller) {
    Step "PyInstaller (this takes several minutes)"
    if (Test-Path (Join-Path $dist "PlasoStudio")) { Remove-Item -Recurse -Force (Join-Path $dist "PlasoStudio") }
    & $py -m PyInstaller --noconfirm --clean --log-level WARN --distpath $dist --workpath (Join-Path $work "pyi") (Join-Path $pk "plaso_studio.spec")
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }
}
$app = Join-Path $dist "PlasoStudio"

Step "Verify the frozen engine"
$env:PLASO_STUDIO_HOME = Join-Path $work "selftest_home"
& (Join-Path $app "plaso-engine.exe") --self-test
$code = $LASTEXITCODE
Remove-Item Env:PLASO_STUDIO_HOME
if ($code -ne 0) { throw "The frozen engine failed its self-test" }
& $py (Join-Path $pk "check_dlls.py") $app
if ($LASTEXITCODE -ne 0) { throw "Some bundled binaries depend on DLLs that a fresh Windows install does not have" }

Step "Licenses and notices"
# plaso and every bundled library are redistributed unmodified; ship their license texts with the app.
& $py (Join-Path $pk "collect_licenses.py") --app $app --notices (Join-Path $root "THIRD-PARTY-NOTICES.md")
if ($LASTEXITCODE -ne 0) { throw "Collecting third-party licenses failed" }
Copy-Item (Join-Path $root "LICENSE") (Join-Path $app "LICENSE.txt") -Force
Copy-Item (Join-Path $root "README.md") (Join-Path $app "README.md") -Force

Step "Package"
New-Item -ItemType Directory -Force $release | Out-Null
$zip = Join-Path $work "payload.zip"
if (Test-Path $zip) { Remove-Item $zip }
Add-Type -AssemblyName System.IO.Compression.FileSystem
[IO.Compression.ZipFile]::CreateFromDirectory($app, $zip, [IO.Compression.CompressionLevel]::Optimal, $false)
$hash = (Get-FileHash $zip -Algorithm SHA256).Hash.Substring(0, 12).ToLower()
$version = (& $py -c "import studio; print(studio.APP_VERSION)").Trim()
$buildId = "$version-$hash"
Set-Content -Path (Join-Path $work "build_id.txt") -Value $buildId -Encoding ascii -NoNewline

$fw = Join-Path $env:WINDIR "Microsoft.NET\Framework64\v4.0.30319"
$csc = Join-Path $fw "csc.exe"
if (-not (Test-Path $csc)) { throw ".NET Framework 4.x C# compiler not found at $csc" }
$out = Join-Path $release "PlasoStudio.exe"
& $csc /nologo /target:winexe /optimize+ /platform:x64 "/out:$out" `
    "/win32icon:$(Join-Path $work 'PlasoStudio.ico')" "/win32manifest:$(Join-Path $pk 'launcher\app.manifest')" `
    "/r:$(Join-Path $fw 'System.IO.Compression.dll')" /r:System.Windows.Forms.dll /r:System.Drawing.dll `
    "/resource:$zip,payload.zip" "/resource:$(Join-Path $work 'build_id.txt'),build_id.txt" `
    (Join-Path $pk "launcher\Launcher.cs")
if ($LASTEXITCODE -ne 0) { throw "Launcher compilation failed" }

$portable = Join-Path $release "PlasoStudio-portable.zip"
Copy-Item $zip $portable -Force

$sums = foreach ($f in @($out, $portable)) {
    "{0}  {1}" -f (Get-FileHash $f -Algorithm SHA256).Hash.ToLower(), (Split-Path $f -Leaf)
}
Set-Content -Path (Join-Path $release "SHA256SUMS.txt") -Value $sums -Encoding ascii

if ($Test) {
    Step "Test the single-file exe (unpack + end-to-end job)"
    $rt = Join-Path $work "test_runtime"
    if (Test-Path $rt) { Remove-Item -Recurse -Force $rt }
    New-Item -ItemType Directory -Force $rt | Out-Null
    $env:PLASO_STUDIO_RUNTIME = $rt
    $p = Start-Process -FilePath $out -ArgumentList "--unpack-only" -Wait -PassThru
    Remove-Item Env:PLASO_STUDIO_RUNTIME
    if ($p.ExitCode -ne 0) { throw "PlasoStudio.exe --unpack-only failed: $(Get-Content (Join-Path $rt 'last-unpack.txt') -ErrorAction SilentlyContinue)" }
    $unpacked = Join-Path $rt $buildId
    & $py (Join-Path $root "tests\smoke_test.py") --app $unpacked --work (Join-Path $work "smoke")
    if ($LASTEXITCODE -ne 0) { throw "The end-to-end smoke test failed" }
}

$size = "{0:N0} MB" -f ((Get-Item $out).Length / 1MB)
Write-Host "`nDone. Build $buildId" -ForegroundColor Green
Write-Host "  Single-file app : $out ($size)"
Write-Host "  Portable folder : $portable"
