# Windows PowerShell 5.1+. Keep downloaded tools private to this checkout.
param([switch]$SetupOnly)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
$tools = Join-Path (Get-Location) '.bancut'
# Only manage BANCUT's own folders, never a user-specified location.
function Initialize-BancutPrivateFolder([string]$Path) {
    $directory = [IO.Directory]::CreateDirectory($Path)
    if ($directory.Attributes -band [IO.FileAttributes]::ReparsePoint) {
        throw 'Use an ordinary private folder for BANCUT data and tools.'
    }
    $acl = $directory.GetAccessControl()
    if ($acl.AreAccessRulesProtected) { return }
    $sid = [Security.Principal.WindowsIdentity]::GetCurrent().User
    $acl.SetAccessRuleProtection($true, $false)
    foreach ($id in @($sid.Value, 'S-1-5-18', 'S-1-5-32-544')) {
        $acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new(
            [Security.Principal.SecurityIdentifier]::new($id), 'FullControl',
            'ContainerInherit,ObjectInherit', 'None', 'Allow'))
    }
    $directory.SetAccessControl($acl)
}
Initialize-BancutPrivateFolder $tools
if (!$env:BANCUT_DATA_DIR -and !$env:DUBCUT_DATA_DIR) {
    Initialize-BancutPrivateFolder (Join-Path (Get-Location) 'data')
}
Add-Type -AssemblyName System.IO.Compression.FileSystem

function Install-ArchiveTools($url, $sha256, $names) {
    $file = Join-Path $tools ([IO.Path]::GetRandomFileName())
    try {
        Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $file
        if ((Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash -ne $sha256) {
            throw "Download verification failed for $url"
        }
        $zip = [IO.Compression.ZipFile]::OpenRead($file)
        try {
            foreach ($name in $names) {
                $entry = $zip.Entries | Where-Object Name -eq $name | Select-Object -First 1
                if (!$entry) { throw "Missing $name in $url" }
                $target = Join-Path $tools $name
                [IO.Compression.ZipFileExtensions]::ExtractToFile($entry, "$target.tmp", $true)
                Move-Item -LiteralPath "$target.tmp" -Destination $target -Force
            }
        } finally { $zip.Dispose() }
    } finally {
        if (Test-Path -LiteralPath $file) { Remove-Item -LiteralPath $file }
    }
}

function Find-BancutTool($name) {
    $local = Join-Path $tools $name
    if (Test-Path -LiteralPath $local) { return $local }
    return (Get-Command $name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1).Source
}

function Test-MediaTool($path) {
    if (!$path) { return $false }
    try {
        $version = & $path -version | Select-Object -First 1
        return ($version -match 'version n?(\d+)\.' -and [int]$Matches[1] -ge 6)
    } catch { return $false }
}

Write-Host 'BANCUT - checking local setup...'
if (!(Test-Path -LiteralPath 'web\dist\index.html')) {
    throw 'The bundled interface is missing. Extract the complete BANCUT folder including web\dist.'
}

$uv = Find-BancutTool 'uv.exe'
if (!$uv) {
    Write-Host 'Downloading uv for Windows x64...'
    Install-ArchiveTools 'https://files.pythonhosted.org/packages/bf/58/06a44d31faa6c149eb8ff52b5f8788a1a7ab49a99600d648c49c96d0f53d/uv-0.14.0-py3-none-win_amd64.whl' 'bf2aa77b0798ddc74520593c4a89f37deca603761eec08a792587a934f42ecb3' @('uv.exe')
    $uv = Join-Path $tools 'uv.exe'
}

$python = Join-Path $tools 'venv\Scripts\python.exe'
if (!(Test-Path -LiteralPath $python)) {
    Write-Host 'Setting up Python 3.12...'
    & $uv venv --python 3.12 (Join-Path $tools 'venv')
    if ($LASTEXITCODE) { throw 'Python setup failed. Check your internet connection.' }
}

Write-Host 'Checking Python packages and speech recognition...'
& $uv pip install --python $python --require-hashes -r requirements.txt
if ($LASTEXITCODE) { throw 'Could not install the Python packages.' }

$device = $env:BANCUT_WHISPER_DEVICE
if (!$device) { $device = $env:DUBCUT_WHISPER_DEVICE }
$blas = Join-Path $tools 'venv\Lib\site-packages\nvidia\cublas\bin\cublas64_12.dll'
if ($device -ne 'cpu' -and !(Test-Path -LiteralPath $blas)) {
    $gpuCount = & $python -c 'import ctranslate2; print(ctranslate2.get_cuda_device_count())'
    if ($LASTEXITCODE -eq 0 -and [int]$gpuCount -gt 0) {
        Write-Host 'NVIDIA GPU detected. Installing cuBLAS for local speech recognition...'
        & $uv pip install --python $python --require-hashes -r scripts/requirements-cuda.txt
        if ($LASTEXITCODE) {
            Write-Warning 'Could not install cuBLAS. Automatic speech recognition can fall back to CPU.'
        }
    }
}

if (!$env:BANCUT_FFMPEG) { $env:BANCUT_FFMPEG = $env:DUBCUT_FFMPEG }
if (!$env:BANCUT_FFPROBE) { $env:BANCUT_FFPROBE = $env:DUBCUT_FFPROBE }
if (!$env:BANCUT_FFMPEG) { $env:BANCUT_FFMPEG = Find-BancutTool 'ffmpeg.exe' }
if (!$env:BANCUT_FFPROBE) { $env:BANCUT_FFPROBE = Find-BancutTool 'ffprobe.exe' }
if (!(Test-MediaTool $env:BANCUT_FFMPEG) -or !(Test-MediaTool $env:BANCUT_FFPROBE)) {
    Write-Host 'Downloading FFmpeg and ffprobe...'
    $url = 'https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip'
    $hash = 'b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd'
    Install-ArchiveTools $url $hash @('ffmpeg.exe', 'ffprobe.exe')
    $env:BANCUT_FFMPEG = Join-Path $tools 'ffmpeg.exe'
    $env:BANCUT_FFPROBE = Join-Path $tools 'ffprobe.exe'
    if (!(Test-MediaTool $env:BANCUT_FFMPEG) -or !(Test-MediaTool $env:BANCUT_FFPROBE)) {
        throw 'FFmpeg or ffprobe could not start.'
    }
}

if ($SetupOnly) { return }
# Store Hub metadata beside the local model on machines with a restricted profile.
if (!$env:HF_HOME) {
    $data = $env:BANCUT_DATA_DIR
    if (!$data) { $data = $env:DUBCUT_DATA_DIR }
    if (!$data) { $data = Join-Path (Get-Location) 'data' }
    $env:HF_HOME = Join-Path $data 'cache\huggingface'
}
if (!$env:HF_HUB_DOWNLOAD_TIMEOUT) { $env:HF_HUB_DOWNLOAD_TIMEOUT = '120' }
$env:HF_HUB_DISABLE_TELEMETRY = '1'
& $python -m scripts.launch
exit $LASTEXITCODE
