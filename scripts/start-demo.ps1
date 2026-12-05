param([switch]$SkipIngestion)

$ErrorActionPreference = 'Stop'
$demoEnvironment = @{
    ECHO_POSTGRES_DB = 'echo_demo'
    ECHO_POSTGRES_USER = 'echo_demo'
    ECHO_POSTGRES_PASSWORD = 'local-synthetic-demo-only'
    ECHO_DB_PORT = '55481'
    ECHO_API_PORT = '18081'
    ECHO_WEB_PORT = '15181'
}
$previousEnvironment = @{}
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    foreach ($name in $demoEnvironment.Keys) {
        $previousEnvironment[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
        [Environment]::SetEnvironmentVariable($name, $demoEnvironment[$name], 'Process')
    }
    docker compose -p echo-nexus-demo -f docker-compose.yml -f docker-compose.demo.yml up -d --build --wait
    if ($LASTEXITCODE) { throw 'Demo containers failed to start.' }
    if (-not $SkipIngestion) {
        .\.venv\Scripts\python.exe scripts/nexus_demo.py
        if ($LASTEXITCODE) { throw 'Demo ingestion or verification failed.' }
    }
    Write-Output 'Workspace at http://localhost:15181. API at http://localhost:18081/docs.'
} finally {
    foreach ($name in $previousEnvironment.Keys) {
        [Environment]::SetEnvironmentVariable($name, $previousEnvironment[$name], 'Process')
    }
    Pop-Location
}
