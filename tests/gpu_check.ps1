# Shows what the graphics card does while LUK is open: idle, then during one Qwen reply.
# Uses the model as LUK loaded it. Usage: powershell -File tests\gpu_check.ps1
$root = Split-Path $PSScriptRoot
Set-Location $root

"--- layers on the GPU"
Get-CimInstance Win32_Process -Filter "Name='llama-server.exe'" | ForEach-Object {
    if ($_.CommandLine -match '(-ngl|--n-gpu-layers|--gpu-layers)\s+(\S+)') { "llama-server $($_.ProcessId): $($Matches[2]) layers" }
}

"--- GPU memory by process (dedicated / shared)"
$dedicated = @{}; $shared = @{}
foreach ($s in (Get-Counter '\GPU Process Memory(*)\Dedicated Usage', '\GPU Process Memory(*)\Shared Usage' -ErrorAction SilentlyContinue).CounterSamples) {
    if ($s.InstanceName -match 'pid_(\d+)') {
        $id = $Matches[1]
        $target = if ($s.Path -match 'dedicated usage$') { $dedicated } else { $shared }
        $target[$id] += $s.CookedValue
    }
}
$dedicated.GetEnumerator() | Sort-Object Value -Descending | Select-Object -First 6 | ForEach-Object {
    $p = Get-Process -Id $_.Key -ErrorAction SilentlyContinue
    "{0,-22} {1,6}: {2,5:N0} MB / {3,4:N0} MB" -f $p.Name, $_.Key, ($_.Value / 1MB), ($shared[$_.Key] / 1MB)
}

# Sampled in one helper process, because starting nvidia-smi for each sample is too slow
$samples = Join-Path $env:TEMP 'luk_gpu.csv'
$smi = Start-Process nvidia-smi -ArgumentList '--query-gpu=utilization.gpu,power.draw,clocks.sm,memory.used', '--format=csv,noheader,nounits', '-lms', '100' -RedirectStandardOutput $samples -NoNewWindow -PassThru
Start-Sleep 5
$idleEnd = (Get-Content $samples).Count

$settings = .\.venv\Scripts\python.exe -c "from app.configuration.settings import load; import json; s=load(); print(json.dumps(dict(model=s.llm_model,num_ctx=s.num_ctx,num_gpu=s.num_gpu,url=s.ollama_url)))" | ConvertFrom-Json
$body = @{ model = $settings.model; think = $false; stream = $false; keep_alive = -1
    messages = @(@{ role = 'user'; content = 'Tell me a story about the sea in about 200 words.' })
    options = @{ num_ctx = $settings.num_ctx; num_gpu = $settings.num_gpu; num_predict = 220; temperature = 0.6 } } | ConvertTo-Json -Depth 5
$job = Start-Job { param($u, $b) Invoke-RestMethod "$u/api/chat" -Method Post -Body $b -ContentType 'application/json' } -ArgumentList $settings.url, $body
Start-Sleep 3
$busyStart = (Get-Content $samples).Count
$engines = (Get-Counter '\GPU Engine(*)\Utilization Percentage' -SampleInterval 2 -ErrorAction SilentlyContinue).CounterSamples
$cpu = (Get-CimInstance Win32_Processor | Measure-Object LoadPercentage -Average).Average
$limits = nvidia-smi -q -d PERFORMANCE,POWER,CLOCK,TEMPERATURE
$busyEnd = (Get-Content $samples).Count
$reply = $job | Wait-Job | Receive-Job
Stop-Process $smi -Confirm:$false
Remove-Job $job

function Show-Range($name, $from, $to) {
    $rows = (Get-Content $samples)[$from..($to - 1)] | ForEach-Object { , ($_ -split ',\s*' | ForEach-Object { [double]$_ }) }
    $m = 0..3 | ForEach-Object { $c = $_; ($rows | ForEach-Object { $_[$c] } | Measure-Object -Average -Maximum) }
    "{0}: load {1:N0}% average, {2:N0}% peak | {3:N0} W average, {4:N0} W peak | {5:N0} MHz | {6:N0} MB" -f $name, $m[0].Average, $m[0].Maximum, $m[1].Average, $m[1].Maximum, $m[2].Average, $m[3].Maximum
}
"--- nvidia-smi"
Show-Range 'idle ' 0 $idleEnd
Show-Range 'reply' $busyStart $busyEnd
"whole computer CPU during the reply: {0:N0}%" -f $cpu
"Qwen: {0:N1} tokens per second, load time {1:N0} ms" -f ($reply.eval_count / ($reply.eval_duration / 1e9)), ($reply.load_duration / 1e6)
"--- what limits the card during the reply"
$limits | Select-String 'Active|Power Limit|Performance State|Slowdown|Graphics  |Average Power|Current Temp|Target' | ForEach-Object { $_.Line.Trim() }
"--- what Task Manager's graphs would show during the reply"
$engines | Where-Object { $_.InstanceName -match 'engtype_(.+)$' -and $_.CookedValue -gt 0.5 } |
    ForEach-Object { $null = $_.InstanceName -match 'pid_(\d+)_luid_(\w+?_\w+?)_phys.*eng_(\d+)_engtype_(.+)$'; [pscustomobject]@{ Pid = $Matches[1]; Adapter = $Matches[2]; Eng = $Matches[3]; Type = $Matches[4]; Load = [math]::Round($_.CookedValue, 1) } } |
    Sort-Object Load -Descending | Select-Object -First 8 | Format-Table -AutoSize
