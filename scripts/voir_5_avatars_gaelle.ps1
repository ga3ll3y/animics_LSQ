# Les avatars SMPL-X des phrases de Gaëlle dans une seule fenêtre aitviewer, en vitrines côte à côte
# (chaque avatar avec sa vidéo au-dessus), lus en même temps.
#     .\scripts\voir_5_avatars_gaelle.ps1
#     .\scripts\voir_5_avatars_gaelle.ps1 -Source mediapipe   # avatars ajustés sur MediaPipe (gaelle_mp_phrase_N)
#     .\scripts\voir_5_avatars_gaelle.ps1 -Phrases 1,3,4      # seulement certaines phrases
#     .\scripts\voir_5_avatars_gaelle.ps1 -SansVideo
# Espace = lecture/pause ; , et . = image précédente / suivante ; P = capture ; Échap = quitter ; souris = tourner.
param([string[]] $Phrases = @("1", "2", "3", "4", "5"),
      [ValidateSet("rtmw", "mediapipe")] [string] $Source = "rtmw",
      [switch] $SansVideo)
$ErrorActionPreference = "Stop"
# avec powershell -File, "-Phrases 1,3" arrive en une seule chaîne
$Phrases = @($Phrases | ForEach-Object { $_ -split "," } | Where-Object { $_ })
$py = "$env:USERPROFILE\anaconda3\envs\signavatars\python.exe"
if ($Source -eq "mediapipe") { $prefix = "gaelle_mp"; $label = "MediaPipe" } else { $prefix = "gaelle"; $label = "RTMW" }
$pkl = @(); $vid = @(); $names = @()
foreach ($i in $Phrases) {
    $p = "D:\LSQ_ANIMATIONS\smplx\${prefix}_phrase_$i.pkl"
    if (-not (Test-Path $p)) { throw "Avatar absent : $p (lancer generer_avatar_smplx_gaelle.ps1 -Source $Source)" }
    $pkl += $p; $vid += "D:\LSQ_ANIMATIONS\videos_gaelle\gaelle_phrase_$i.mp4"; $names += "$label - phrase $i"
}
$opts = @("play_5_avatars.py", "--pkl") + $pkl + @("--names") + $names
if (-not $SansVideo) { $opts += @("--video") + $vid }
# aitviewer lit le chemin du modèle SMPL-X dans aitvconfig.yaml du dossier courant
Push-Location (Join-Path (Split-Path (Split-Path $PSScriptRoot -Parent) -Parent) "SignAvatars\visualizer\examples")
try { & $py @opts } finally { Pop-Location }
