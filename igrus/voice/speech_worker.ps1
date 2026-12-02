# Long-lived offline speech process using the voices built into Windows.
# Reads one base64-encoded UTF-8 sentence per line from stdin and prints OK or ERR for each.
# Text is only ever passed to Speak(); it is never evaluated as script.
param([string]$VoiceName = "", [int]$Rate = 0)

$ErrorActionPreference = "Stop"
try {
    Add-Type -AssemblyName System.Speech
    $synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
    $synth.SetOutputToDefaultAudioDevice()
    if ($VoiceName) { try { $synth.SelectVoice($VoiceName) } catch { } }
    $synth.Rate = $Rate
    [Console]::Out.WriteLine("READY")
} catch {
    [Console]::Out.WriteLine("FAIL " + $_.Exception.Message)
    exit 1
}

while ($null -ne ($line = [Console]::In.ReadLine())) {
    try {
        $text = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($line))
        # Re-select the output so a changed audio device is picked up.
        $synth.SetOutputToDefaultAudioDevice()
        $synth.Speak($text)
        [Console]::Out.WriteLine("OK")
    } catch {
        [Console]::Out.WriteLine("ERR " + $_.Exception.Message)
    }
}
