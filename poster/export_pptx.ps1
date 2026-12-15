param(
    [string]$InputPptx = "D:\shares\NLP\NLP-FinalProject\poster\A6_Poster_TestTimeScaling.pptx",
    [string]$OutputPdf = "D:\shares\NLP\NLP-FinalProject\poster\A6_Poster_TestTimeScaling.pdf",
    [string]$OutputPng = "D:\shares\NLP\NLP-FinalProject\poster\A6_Poster_TestTimeScaling.png"
)

$ErrorActionPreference = "Stop"
$ppt = $null
$pres = $null
try {
    $ppt = New-Object -ComObject PowerPoint.Application
    $pres = $ppt.Presentations.Open($InputPptx, $true, $false, $false)
    # 32 = ppSaveAsPDF
    $pres.SaveAs($OutputPdf, 32)
    # Export Slide 1 at high resolution (A2 aspect ratio: 42.0 x 59.4 cm -> 2400 x 3394 px)
    $pres.Slides.Item(1).Export($OutputPng, "PNG", 2400, 3394)
    Write-Output "Exported PDF: $OutputPdf"
    Write-Output "Exported PNG: $OutputPng"
} finally {
    if ($pres -ne $null) { try { $pres.Close() } catch {} }
    if ($ppt -ne $null) { try { $ppt.Quit() } catch {} }
    [System.GC]::Collect()
    [System.GC]::WaitForPendingFinalizers()
}
