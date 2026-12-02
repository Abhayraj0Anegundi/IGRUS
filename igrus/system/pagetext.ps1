# Prints the visible text of the page in front in one browser window, and only if the window's
# title shows it is the expected search. Values arrive as environment variables.
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$automation = [System.Windows.Automation.AutomationElement]
$window = $automation::FromHandle([IntPtr][long]$env:IGRUS_WINDOW)
if (-not $window.Current.Name.StartsWith($env:IGRUS_TITLE, [StringComparison]::OrdinalIgnoreCase)) { exit 2 }

$isDocument = New-Object System.Windows.Automation.PropertyCondition($automation::ControlTypeProperty,
    [System.Windows.Automation.ControlType]::Document)
# Only the web page itself (documents), never the browser's own bars or other tabs.
$always = [System.Windows.Automation.Condition]::TrueCondition
$best = ''
foreach ($attempt in 1..4) {
    foreach ($document in $window.FindAll([System.Windows.Automation.TreeScope]::Descendants, $isDocument)) {
        if ($document.Current.IsOffscreen) { continue }
        $lines = New-Object System.Collections.Generic.List[string]
        $length = 0; $last = ''
        foreach ($element in $document.FindAll([System.Windows.Automation.TreeScope]::Descendants, $always)) {
            if ($element.Current.ControlType -ne [System.Windows.Automation.ControlType]::Text) { continue }
            $name = $element.Current.Name.Trim()
            if (-not $name -or $name -eq $last) { continue }
            $lines.Add($name); $last = $name; $length += $name.Length
            if ($length -gt 12000) { break }
        }
        $text = $lines -join "`n"
        if ($text.Length -gt $best.Length) { $best = $text }
    }
    if ($best.Length -gt 800) { break }
    Start-Sleep -Milliseconds 1200  # the browser builds the page's text on first ask
}
Write-Output $best
