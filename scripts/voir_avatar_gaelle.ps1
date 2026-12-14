# Ouvre l'avatar SMPL-X d'une phrase de Gaëlle dans aitviewer (lecteur SignAvatars), avec la vidéo en vignette.
#     .\scripts\voir_avatar_gaelle.ps1 -Phrase 3
#     .\scripts\voir_avatar_gaelle.ps1 -Phrase 3 -SansVideo
# Espace = lecture/pause ; , et . = image précédente / suivante ; P = capture ; Échap = quitter ; souris = tourner autour de l'avatar.
param([ValidateRange(1, 5)][int] $Phrase = 1, [switch] $SansVideo)
$ErrorActionPreference = "Stop"
$py = "$env:USERPROFILE\anaconda3\envs\signavatars\python.exe"
$pkl = "D:\LSQ_ANIMATIONS\smplx\gaelle_phrase_$Phrase.pkl"
if (-not (Test-Path $pkl)) { throw "Avatar absent : $pkl (lancer generer_avatar_smplx_gaelle.ps1)" }
$opts = @("play_video_avatar.py", "--pkl_file_path", $pkl)
if (-not $SansVideo) { $opts += @("--video_path", "D:\LSQ_ANIMATIONS\videos_gaelle\gaelle_phrase_$Phrase.mp4") }
# aitviewer lit le chemin du modèle SMPL-X dans aitvconfig.yaml du dossier courant
Push-Location (Join-Path (Split-Path (Split-Path $PSScriptRoot -Parent) -Parent) "SignAvatars\visualizer\examples")
try { & $py @opts } finally { Pop-Location }
