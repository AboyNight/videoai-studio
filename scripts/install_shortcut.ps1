# Crée un raccourci "VideoAI Studio" sur le bureau Windows.
# Exécution : clic droit sur le fichier -> "Exécuter avec PowerShell"
$WshShell = New-Object -ComObject WScript.Shell
$Desktop = [Environment]::GetFolderPath("Desktop")
$Shortcut = $WshShell.CreateShortcut("$Desktop\VideoAI Studio.lnk")
$Root = "E:\VideoAI_Studio"
$Target = Join-Path $PSScriptRoot "run_studio.bat"
if (Test-Path (Join-Path $Root "Lancer_VideoAI_Studio.bat")) {
    $Target = Join-Path $Root "Lancer_VideoAI_Studio.bat"
}
$Shortcut.TargetPath = $Target
$Shortcut.WorkingDirectory = Split-Path $Target
$Shortcut.Description = "Studio de montage vidéo IA local"
$Shortcut.Save()
Write-Host "Raccourci créé sur le bureau : $Desktop\VideoAI Studio.lnk"
