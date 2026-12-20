# Export a read-only copy with native Microsoft Word pagination, without rewriting the DOCX.
param (
    [Parameter(Mandatory=$true)][string]$Document,
    [Parameter(Mandatory=$true)][string]$Output
)
$ErrorActionPreference = 'Stop'
$source = (Resolve-Path -LiteralPath $Document).Path
$target = [System.IO.Path]::GetFullPath($Output)
if ([System.IO.Path]::GetExtension($target) -ne '.pdf' -or [System.IO.Path]::GetExtension($source) -ne '.docx') {
    throw 'Expected DOCX input and PDF output.'
}
$word = $null
$file = $null
try {
    $word = New-Object -ComObject Word.Application
    $word.Visible = $false
    $word.DisplayAlerts = 0
    $word.AutomationSecurity = 3
    $file = $word.Documents.Open($source, $false, $true, $false)
    $file.Repaginate()
    $null = $file.Fields.Update()
    foreach ($section in $file.Sections) {
        $null = $section.Footers.Item(1).Range.Fields.Update()
    }
    $file.Repaginate()
    $pages = $file.ComputeStatistics(2)
    $file.ExportAsFixedFormat($target, 17)
    Write-Output "$pages pages -> $target"
} finally {
    if ($null -ne $file) { $file.Close(0) }
    if ($null -ne $word) { $word.Quit(0) }
    [System.GC]::Collect()
    [System.GC]::WaitForPendingFinalizers()
}
