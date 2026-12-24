param([string]$PythonPath)
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    if (-not $PythonPath) {
        $localPython = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
        if (Test-Path $localPython) {
            $PythonPath = $localPython
        } elseif (Get-Command python -ErrorAction SilentlyContinue) {
            $PythonPath = (Get-Command python).Source
        } else {
            $runtime = Get-ChildItem 'C:/Program Files/WindowsApps/OpenAI.CodexPrimaryRuntime.*/dependencies/python/python.exe' -ErrorAction SilentlyContinue | Sort-Object FullName -Descending | Select-Object -First 1
            if (-not $runtime) { throw 'Python not found. Install Python and requirements.txt, or pass -PythonPath.' }
            $PythonPath = $runtime.FullName
        }
    }
    & $PythonPath -u -c "import sys,runpy; sys.path.insert(0,'.runtime-packages'); runpy.run_path('generate_course.py',run_name='__main__')"
    if ($LASTEXITCODE -ne 0) { throw "Course generation exited with code $LASTEXITCODE" }
} finally {
    Pop-Location
}
