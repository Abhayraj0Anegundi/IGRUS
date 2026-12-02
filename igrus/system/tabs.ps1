# Lists the tabs of browser windows, or selects one. Values arrive as environment variables.
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$automation = [System.Windows.Automation.AutomationElement]
$types = [System.Windows.Automation.ControlType]
$walker = [System.Windows.Automation.TreeWalker]::ControlViewWalker

function Get-Tabs($handle) {
    $window = $automation::FromHandle([IntPtr][long]$handle)
    $isTab = New-Object System.Windows.Automation.PropertyCondition($automation::ControlTypeProperty, $types::TabItem)
    foreach ($tab in $window.FindAll([System.Windows.Automation.TreeScope]::Descendants, $isTab)) {
        # Web pages can draw their own "tabs": anything inside the page itself is not a browser tab.
        $parent = $walker.GetParent($tab); $inPage = $false
        while ($parent -and $parent -ne $window) {
            if ($parent.Current.ControlType -eq $types::Document) { $inPage = $true; break }
            $parent = $walker.GetParent($parent)
        }
        if (-not $inPage) { $tab }
    }
}

function Get-Selection($tab) {
    $pattern = $null
    if ($tab.TryGetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern, [ref]$pattern)) { return $pattern }
    return $null
}

# Browsers add changing text such as "Memory usage - 25 MB" to a tab's name.
function Get-Name($tab) { $tab.Current.Name -replace ' - (High )?[Mm]emory [Uu]sage.*$', '' }

function Get-CloseButton($tab) {
    $isButton = New-Object System.Windows.Automation.PropertyCondition($automation::ControlTypeProperty, $types::Button)
    foreach ($button in $tab.FindAll([System.Windows.Automation.TreeScope]::Descendants, $isButton)) {
        if ($button.Current.Name -match '(?i)close') { return $button }
    }
    return $null
}

if ($env:IGRUS_MODE -eq 'select' -or $env:IGRUS_MODE -eq 'close') {
    $tabs = @(Get-Tabs $env:IGRUS_WINDOW)
    $tab = $tabs[[int]$env:IGRUS_INDEX]
    if (-not $tab -or (Get-Name $tab) -ne $env:IGRUS_NAME) { Write-Output 'CHANGED'; exit 0 }
    $selection = Get-Selection $tab
    if ($env:IGRUS_MODE -eq 'close') {
        # Press this tab's own close button, so no other tab can be closed by mistake.
        $button = Get-CloseButton $tab
        if (-not $button -and $selection) {
            $selection.Select()  # some browsers only show the button on the tab in front
            Start-Sleep -Milliseconds 400
            $tab = @(Get-Tabs $env:IGRUS_WINDOW)[[int]$env:IGRUS_INDEX]
            if (-not $tab -or (Get-Name $tab) -ne $env:IGRUS_NAME) { Write-Output 'CHANGED'; exit 0 }
            $button = Get-CloseButton $tab
        }
        if (-not $button) { Write-Output 'NO'; exit 0 }
        $button.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
        Write-Output 'OK'
        exit 0
    }
    if (-not $selection) { Write-Output 'NO'; exit 0 }
    $selection.Select()
    Start-Sleep -Milliseconds 150
    if ($selection.Current.IsSelected) { Write-Output 'OK' } else { Write-Output 'NO' }
    exit 0
}

$found = @()
foreach ($handle in $env:IGRUS_WINDOW.Split(',')) {
    $index = 0
    foreach ($tab in @(Get-Tabs $handle)) {
        $found += [pscustomobject]@{ window = [long]$handle; index = $index; name = (Get-Name $tab) }
        $index++
    }
}
ConvertTo-Json -Compress -InputObject @($found)
