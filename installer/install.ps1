# Installs or updates FTC Blocks on Windows, for this user only. "Install FTC Blocks.bat" runs it.
#   -Remove   takes the app away again. Projects and the .ftcblocks folder (settings, older versions of files) stay.
param([switch]$Remove, [switch]$NoStart, [string]$Zip = "https://github.com/yuval123456878910/java_block/archive/refs/heads/main.zip")
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"   # with the progress bar, downloads take many times as long
try { [Net.ServicePointManager]::SecurityProtocol = "Tls12" } catch { }

$place = Join-Path $env:LOCALAPPDATA "FTC Blocks"
$app = Join-Path $place "app"
$new = Join-Path $place "new"
$python = Join-Path $place "python"
$env:UV_PYTHON_INSTALL_DIR = Join-Path $place "runtime"
# Settings of another Python on this computer would make ours load the wrong files.
Remove-Item Env:PYTHONHOME, Env:PYTHONPATH -ErrorAction SilentlyContinue
$env:UV_CACHE_DIR = Join-Path $place "cache"
$links = @([Environment]::GetFolderPath("Desktop"), [Environment]::GetFolderPath("Programs")) | Where-Object { $_ } | ForEach-Object { Join-Path $_ "FTC Blocks.lnk" }

function Step($text) { Write-Host "  $text" }
function Run($program) {
    & $program @args
    if ($LASTEXITCODE) { throw "$(Split-Path $program -Leaf) stopped with error $LASTEXITCODE." }
}
function Drop($path) { if (Test-Path -LiteralPath $path) { Remove-Item -LiteralPath $path -Recurse -Force } }

try {
    $open = @(Get-Process -Name python, pythonw -ErrorAction SilentlyContinue | Where-Object { $_.Path -and $_.Path.StartsWith($place, "OrdinalIgnoreCase") })
    if ($open.Count) { throw "FTC Blocks is open. Close it first, then try again." }

    if ($Remove) {
        foreach ($x in $links) { Drop $x }
        foreach ($x in "app", "new", "python", "runtime", "cache", "tool", "download.zip", "uv.zip") { Drop (Join-Path $place $x) }
        Write-Host "FTC Blocks was removed. Your projects and the .ftcblocks folder in your home folder are still there."
        exit 0
    }

    Write-Host "Installing FTC Blocks. This takes a few minutes the first time."
    New-Item -ItemType Directory -Force $place | Out-Null

    Step "Getting FTC Blocks..."
    Drop $new
    $file = Join-Path $place "download.zip"
    Invoke-WebRequest -UseBasicParsing $Zip -OutFile $file
    Expand-Archive -LiteralPath $file -DestinationPath $new -Force
    $bytes = [IO.File]::ReadAllBytes($file)
    $commit = [Text.Encoding]::ASCII.GetString($bytes, $bytes.Length - 40, 40)   # GitHub writes it at the end of the zip
    Remove-Item -LiteralPath $file
    $source = Get-ChildItem -LiteralPath $new -Directory | Where-Object { Test-Path (Join-Path $_.FullName "ftcblocks") } | Select-Object -First 1
    if (-not $source) { throw "The download is not complete." }

    $tool = Join-Path $place "tool"
    $uv = Join-Path $tool "uv.exe"
    if (-not (Test-Path $uv)) {
        Step "Getting uv, which installs Python..."
        $kind = if ($env:PROCESSOR_ARCHITECTURE -eq "ARM64") { "aarch64" } else { "x86_64" }
        $file = Join-Path $place "uv.zip"
        Invoke-WebRequest -UseBasicParsing "https://github.com/astral-sh/uv/releases/latest/download/uv-$kind-pc-windows-msvc.zip" -OutFile $file
        Expand-Archive -LiteralPath $file -DestinationPath $tool -Force
        Remove-Item -LiteralPath $file
    }

    Step "Getting Python and the parts that the app needs..."
    $exe = Join-Path $python "Scripts\python.exe"
    # A Python of its own, so that nothing else on this computer changes.
    if (-not (Test-Path $exe)) { Run $uv venv --quiet --python 3.12 --managed-python $python }
    Run $uv pip install --quiet --python $exe -r (Join-Path $source.FullName "pyproject.toml")

    # Only now, when everything else worked, the new version takes the place of the old one.
    if ($commit -match '^[0-9a-f]{40}$') { [IO.File]::WriteAllText((Join-Path $source.FullName ".version"), $commit) }
    Drop $app
    Move-Item -LiteralPath $source.FullName -Destination $app
    Drop $new

    Step "Making the icons..."
    $shell = New-Object -ComObject WScript.Shell
    foreach ($x in $links) {
        $link = $shell.CreateShortcut($x)
        $link.TargetPath = Join-Path $python "Scripts\pythonw.exe"
        $link.Arguments = "-E -m ftcblocks"   # -E: without the settings of another Python
        $link.WorkingDirectory = $app
        $link.IconLocation = Join-Path $app "installer\ftcblocks.ico"
        $link.Description = "FTC robot code as blocks and Java"
        $link.Save()
    }
    Write-Host "Done. FTC Blocks is on your desktop and in the Start menu. Help > Update FTC Blocks gets newer versions."
    if (-not $NoStart) { Start-Process -FilePath (Join-Path $python "Scripts\pythonw.exe") -ArgumentList "-E", "-m", "ftcblocks" -WorkingDirectory $app }
    exit 0
} catch {
    Write-Host "Error: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
