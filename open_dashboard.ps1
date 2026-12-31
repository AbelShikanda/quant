param(
    [int]$Port = 8010,
    [switch]$NoBrowser
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$pythonw = Join-Path $root ".venv\Scripts\pythonw.exe"
$launcherArgs = @("-m", "goldbot.launcher", "--port", "$Port")
if ($NoBrowser) { $launcherArgs += "--no-browser" }
# Do not use -Wait here: it waits for the detached dashboard server child too.
Start-Process -FilePath $pythonw -ArgumentList $launcherArgs -WorkingDirectory $root
exit 0
