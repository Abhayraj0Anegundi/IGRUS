# Finds the controls in one window that match a name, or presses exactly one that was found before.
# All values arrive as environment variables. Nothing is pressed in "find" mode.
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$automation = [System.Windows.Automation.AutomationElement]
$types = [System.Windows.Automation.ControlType]
$walker = [System.Windows.Automation.TreeWalker]::ControlViewWalker
$wanted = $env:IGRUS_CLICK_NAME.Trim().ToLowerInvariant()
$window = $automation::FromHandle([IntPtr][long]$env:IGRUS_CLICK_WINDOW)

# Something is clickable if Windows offers a way to press, pick or switch it.
function Get-Pattern($element) {
    $pattern = $null
    foreach ($kind in @([System.Windows.Automation.InvokePattern]::Pattern,
            [System.Windows.Automation.SelectionItemPattern]::Pattern,
            [System.Windows.Automation.TogglePattern]::Pattern)) {
        if ($element.TryGetCurrentPattern($kind, [ref]$pattern)) { return $pattern }
    }
    return $null
}

function Get-Id($element) { ($element.GetRuntimeId() | ForEach-Object { "$_" }) -join '.' }

function Get-Context($element) {
    $parent = $walker.GetParent($element)
    while ($parent -and $parent -ne $window) {
        if ($parent.Current.Name) { return $parent.Current.Name }
        $parent = $walker.GetParent($parent)
    }
    return ''
}

function Find-Matches {
    $exact = @(); $partial = @()
    foreach ($element in $window.FindAll([System.Windows.Automation.TreeScope]::Descendants,
            [System.Windows.Automation.Condition]::TrueCondition)) {
        $info = $element.Current
        if (-not $info.Name -or -not $info.IsEnabled -or $info.IsOffscreen) { continue }
        $lower = $info.Name.Trim().ToLowerInvariant()
        if (-not $lower.Contains($wanted) -or -not (Get-Pattern $element)) { continue }
        if ($lower -eq $wanted) { $exact += $element }
        elseif ($wanted.Length -ge 4 -and $lower.Contains($wanted)) { $partial += $element }
    }
    # A part of a name counts only when nothing has exactly that name.
    if ($exact.Count) { return $exact }
    return $partial
}

function Describe($element) {
    $info = $element.Current
    [pscustomobject]@{
        name = $info.Name.Trim()
        kind = $info.ControlType.ProgrammaticName.Replace('ControlType.', '')
        automationId = $info.AutomationId
        id = Get-Id $element
        context = Get-Context $element
    }
}

$found = @(Find-Matches)
if (-not $found.Count) { Start-Sleep -Milliseconds 700; $found = @(Find-Matches) }  # browsers build the list on first ask

if ($env:IGRUS_CLICK_MODE -ne 'press') {
    ConvertTo-Json -Compress -InputObject @($found | Select-Object -First 8 | ForEach-Object { Describe $_ })
    exit 0
}

# Press only if there is still exactly one match and it is the very control that was shown.
if ($found.Count -ne 1) { Write-Output 'CHANGED'; exit 0 }
$element = $found[0]
$now = Describe $element
if ($now.id -ne $env:IGRUS_CLICK_ID -or $now.name -ne $env:IGRUS_CLICK_FOUND) { Write-Output 'CHANGED'; exit 0 }
$pattern = Get-Pattern $element
if ($pattern -is [System.Windows.Automation.InvokePattern]) { $pattern.Invoke() }
elseif ($pattern -is [System.Windows.Automation.SelectionItemPattern]) { $pattern.Select() }
elseif ($pattern -is [System.Windows.Automation.TogglePattern]) { $pattern.Toggle() }
else { Write-Output 'CANNOT'; exit 0 }
Write-Output 'OK'
