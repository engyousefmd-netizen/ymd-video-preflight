# Build and smoke-test an unsigned Windows x64 portable ZIP.
# Run from the repository using Python 3.12 x64 with Tk and PyInstaller 6.x.
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
$root = (Get-Location).Path
$expectedVersion = "0.2.3"
$version = (& python -c "import ymd_preflight; print(ymd_preflight.__version__)").Trim()
if ($LASTEXITCODE -or $version -ne $expectedVersion) { throw "Expected application version $expectedVersion." }
$bits = (& python -c "import struct; print(8*struct.calcsize('P'))").Trim()
if ($LASTEXITCODE -or $bits -ne "64") { throw "Use x64 Python." }
$ffmpeg = (Get-Command ffmpeg -CommandType Application -ErrorAction Stop).Source
$ffprobe = (Get-Command ffprobe -CommandType Application -ErrorAction Stop).Source
$real = $null
if ($env:ChocolateyInstall) {
    $toolsDir = Join-Path $env:ChocolateyInstall "lib/ffmpeg/tools"
    if (Test-Path $toolsDir) {
        $real = Get-ChildItem $toolsDir -Filter ffmpeg.exe -File -Recurse |
            Where-Object { Test-Path (Join-Path $_.DirectoryName "ffprobe.exe") } | Select-Object -First 1
    }
}
$env:PATH = "$(Split-Path $ffmpeg);$(Split-Path $ffprobe);$env:PATH"
if ($real) { $env:PATH = "$($real.DirectoryName);$env:PATH" }
if (-not $env:PATHEXT) { $env:PATHEXT = ".COM;.EXE;.BAT;.CMD" }
$sampleDir = Join-Path $root "examples/media"
python -m PyInstaller --noconfirm --clean --onedir --windowed --name YMDVideoPreflight --paths $root `
    --add-data "${sampleDir}:examples/media" --distpath dist --workpath build/portable --specpath build/portable scripts/portable_entry.py
if ($LASTEXITCODE) { throw "PyInstaller failed: $LASTEXITCODE" }

$bundle = Join-Path $root "dist/YMDVideoPreflight"
$exe = Join-Path $bundle "YMDVideoPreflight.exe"
Copy-Item LICENSE (Join-Path $bundle "LICENSE-YMD.txt")
Copy-Item docs/PORTABLE.md (Join-Path $bundle "START-HERE.md")
Copy-Item docs/RELEASE_NOTES_0.2.3.md (Join-Path $bundle "RELEASE-NOTES.md")
python scripts/portable_notices.py $bundle
if ($LASTEXITCODE) { throw "Could not stage third-party license notices." }
if (Get-ChildItem -Recurse $bundle -Include ffmpeg.exe,ffprobe.exe,ffplay.exe) {
    throw "The ZIP must not accidentally redistribute FFmpeg."
}

# Check the frozen app can create its real window and that --cli performs a
# real media scan using the system FFmpeg. All smoke files are outside the ZIP.
$smoke = Join-Path $root "build/portable-smoke"
if (Test-Path $smoke) { Remove-Item $smoke -Recurse -Force }
New-Item -ItemType Directory $smoke | Out-Null
$env:YMD_PORTABLE_LOG = Join-Path $smoke "portable-process.log"
$probePath = Join-Path $smoke "window.json"
$proc = Start-Process -FilePath $exe -ArgumentList @("--portable-smoke", "--sample-ui", "--output", "`"$probePath`"") -PassThru
try {
    if (!$proc.WaitForExit(60000)) { $proc.Kill(); throw "Portable window startup timed out." }
    if ($proc.ExitCode -ne 0) { throw "Portable window startup failed: $($proc.ExitCode)" }
    $details = Get-Content $probePath -Raw -Encoding utf8
    Write-Host "Portable diagnostic: $details"
    python -c 'import json,sys; w=json.load(open(sys.argv[1],encoding="utf-8")); assert w["frozen"] and w["tk"] and w["window_title"] and w["ffmpeg"] and w["ffprobe"] and w["sample_ui_scan"] and w["sample_ui_compact_review"] and w["version"] == sys.argv[2].strip(), w' "$probePath" "$expectedVersion"
    if ($LASTEXITCODE) { throw "Portable window failed the smoke check." }

    $inputVideo = Join-Path $smoke "sample video.mp4"
    $inputSrt = Join-Path $smoke "sample captions.srt"
    Copy-Item examples/media/synthetic-review.mp4 $inputVideo
    Copy-Item examples/media/captions.srt $inputSrt
    $before = (Get-FileHash $inputVideo -Algorithm SHA256).Hash
    $out = Join-Path $smoke "reports"
    $proc = Start-Process -FilePath $exe -ArgumentList @("--cli", "`"$inputVideo`"", "--srt", "`"$inputSrt`"", "--output", "`"$out`"", "--fail-on", "never") -PassThru
    if (!$proc.WaitForExit(90000)) { $proc.Kill(); throw "Portable sample scan timed out." }
    if ($proc.ExitCode -ne 0) { throw "Portable sample scan failed: $($proc.ExitCode)" }
    $after = (Get-FileHash $inputVideo -Algorithm SHA256).Hash
    if ($after -ne $before) { throw "Portable sample scan modified its source." }
    python -c 'import json,pathlib,sys; out=pathlib.Path(sys.argv[1]); r=json.loads((out/"report.json").read_text(encoding="utf-8")); assert r["analysis"]["full_scan"] and r["events"]["black"] and r["subtitles"]["issues"] and (out/"report.html").is_file(), r["summary"]' "$out"
    if ($LASTEXITCODE) { throw "Portable sample did not generate the expected reports." }
} catch {
    if (Test-Path $env:YMD_PORTABLE_LOG) { Get-Content $env:YMD_PORTABLE_LOG }
    throw
} finally {
    Remove-Item Env:YMD_PORTABLE_LOG -ErrorAction SilentlyContinue
}

$zip = Join-Path $root "dist/YMD-Video-Preflight-v$version-Windows-x64-Portable.zip"
Compress-Archive -Path $bundle -DestinationPath $zip -CompressionLevel Optimal -Force
$sum = (Get-FileHash $zip -Algorithm SHA256).Hash.ToLowerInvariant()
"$sum  $(Split-Path $zip -Leaf)" | Set-Content -Encoding ascii "$zip.sha256"
Write-Host "Verified window and sample scan; packaged $zip."
