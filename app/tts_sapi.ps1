param(
    [Parameter(Mandatory=$true)][string]$TextFile,
    [string]$Voice = "",
    [int]$Rate = 0,
    [int]$Volume = 100,
    [Parameter(Mandatory=$true)][string]$Out
)

$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Speech
$text = [System.IO.File]::ReadAllText($TextFile, [System.Text.Encoding]::UTF8)
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
if ($Voice) { $synth.SelectVoice($Voice) }
if ($Rate -lt -10) { $Rate = -10 }
if ($Rate -gt 10) { $Rate = 10 }
$synth.Rate = $Rate
$synth.Volume = [Math]::Max(0, [Math]::Min(100, $Volume))
$synth.SetOutputToWaveFile($Out)
$synth.Speak($text)
$synth.Dispose()
