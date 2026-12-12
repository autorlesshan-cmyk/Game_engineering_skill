$ErrorActionPreference = "Continue"
$root = "D:\ue-verify-agent"
$repo = Join-Path $root "repo"
$run  = Join-Path $root "run"

# 只在自己的目录活动
if (-not (Test-Path $repo)) { exit }

$env:GIT_SSH_COMMAND = "ssh -i `"$root\.ssh\id_ed25519`" -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new"

Set-Location $repo
git fetch origin main 2>$null
$remote = git rev-parse origin/main
$local  = git rev-parse main

if ($remote -ne $local) {
    git pull --ff-only origin main
    "pull ok: $remote" | Out-File (Join-Path $root "agent.log") -Append -Encoding utf8

    # 解压最新的验收包并运行
    if (Test-Path (Join-Path $run "ue-verify-kit")) {
        Remove-Item -Recurse -Force (Join-Path $run "ue-verify-kit") -ErrorAction SilentlyContinue
    }
    Expand-Archive -Path (Join-Path $repo "dist\ue-verify-bundle.zip") -DestinationPath $run -Force

    Set-Location (Join-Path $run "ue-verify-kit")
    $env:PYTHONIOENCODING = "utf-8"
    $env:PYTHONUTF8 = "1"
    python -u verify_all_ue.py *> (Join-Path $run "ue-verify-kit\verify-run.log")
    "verify exit: $LASTEXITCODE" | Out-File (Join-Path $root "agent.log") -Append -Encoding utf8
} else {
    "no new commits" | Out-File (Join-Path $root "agent.log") -Append -Encoding utf8
}

# 把最新报告推送到 reports-windows 分支
$report = Get-ChildItem (Join-Path $run "ue-verify-kit\验证报告-*.md") -ErrorAction SilentlyContinue | Sort-Object LastWriteTime | Select-Object -Last 1
if ($report) {
    Set-Location $repo
    git checkout --quiet reports-windows 2>$null
    if (-not $?) { git checkout --quiet --orphan reports-windows }
    New-Item -ItemType Directory -Force -Path (Join-Path $repo "reports\windows") | Out-Null
    Copy-Item $report.FullName (Join-Path $repo "reports\windows\latest.md") -Force
    git config user.email "agent@local"
    git config user.name "ue-verify-agent"
    git add reports/windows
    git commit -m "report: windows auto $(Get-Date -Format 'yyyy-MM-dd HH:mm')" 2>$null
    git push origin reports-windows --force 2>$null
    git checkout --quiet main 2>$null
    "report pushed" | Out-File (Join-Path $root "agent.log") -Append -Encoding utf8
}
