#requires -Version 5.1
# Local read-only preflight. The supervisor retains the private output locally.
[CmdletBinding()]
param()
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
try {
    $adapters = @(Get-NetAdapter -Physical -ErrorAction Stop)
    $up = @($adapters | Where-Object { $_.Status -eq 'Up' })
    $target = @($up | Where-Object {
        $_.InterfaceDescription -like '*Qualcomm*7800*' -and
        $_.DriverFileName -eq 'qcwlanhmt8380.sys' -and
        $_.DriverVersion -eq '1.0.4374.1300' -and $_.HardwareInterface
    })
    if ($target.Count -ne 1) { throw 'Expected one up reviewed adapter.' }
    $adapter = $target[0]
    $device = Get-Item -LiteralPath ('HKLM:\SYSTEM\CurrentControlSet\Enum\' + $adapter.PnPDeviceID)
    $settings = Get-Item -LiteralPath ('HKLM:\SYSTEM\CurrentControlSet\Control\Class\' + $device.GetValue('Driver'))
    if ([Guid]$settings.GetValue('NetCfgInstanceId') -ne [Guid]$adapter.InterfaceGuid) {
        throw 'Interface association changed.'
    }
    $service = Get-Item -LiteralPath ('HKLM:\SYSTEM\CurrentControlSet\Services\' + $device.GetValue('Service'))
    $image = [string]$service.GetValue('ImagePath')
    if ($image -notmatch '^\\SystemRoot\\System32\\DriverStore\\FileRepository\\qcwlanhmt8380\.inf_arm64_[a-f0-9]+\\qcwlanhmt8380\.sys$') {
        throw 'Unexpected driver location.'
    }
    $file = Join-Path $env:WINDIR $image.Substring('\SystemRoot\'.Length)
    $digest = (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash.ToLowerInvariant()
    $keywords = [ordered]@{}
    foreach ($name in @('*PtpHardwareTimestamp','*SoftwareTimestamp')) {
        $value = $null
        if ($settings.GetValueNames() -contains $name) {
            $value = [string]$settings.GetValue($name)
            if ($value -notin @('0','1')) { throw 'Unknown keyword value.' }
        }
        $keywords[$name] = $value
    }
    $luid = [string]$adapter.NetLuid
    if ($luid -notmatch '^[1-9][0-9]+$') { throw 'Missing interface LUID.' }
    [ordered]@{
        index = [int]$adapter.ifIndex
        guid = ([Guid]$adapter.InterfaceGuid).ToString('D')
        luid = $luid
        driver = $digest
        version = [string]$adapter.DriverVersion
        physical_entries = $adapters.Count
        up = $up.Count
        ethernet_up = @($up | Where-Object { [int]$_.InterfaceType -eq 6 }).Count
        keywords = $keywords
    } | ConvertTo-Json -Compress -Depth 3
    exit 0
} catch {
    [Console]::Error.WriteLine('Timestamp inventory unavailable or incompatible. Inspect local build and active interface identity.')
    exit 2
}
