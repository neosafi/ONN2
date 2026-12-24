$ErrorActionPreference = "Stop"
$PythonCommand = Get-Command python -ErrorAction Stop
& $PythonCommand.Source -m venv .venv
& .\.venv\Scripts\python.exe -m pip install --upgrade pip
& .\.venv\Scripts\python.exe -m pip install -e ".[dev]"
& .\.venv\Scripts\cf.exe init
Write-Host "Setup complete. Start with: .\.venv\Scripts\cf.exe doctor"

