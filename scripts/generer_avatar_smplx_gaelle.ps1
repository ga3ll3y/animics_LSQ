# Avatar SMPL-X (SignAvatars) des phrases de Gaëlle, ajusté sur les points 2D extraits avec Uni-Sign (RTMW).
# La comparaison RTMW / MediaPipe (Uni-Sign\script\compare_mediapipe_rtmw.py) montre que RTMW ne perd pas
# les mains levées (100 % contre 94 % pour MediaPipe) : ses points remplacent ceux de ViTPose+ pour l'ajustement.
# MediaPipe (profondeur des bras), HaMeR (doigts en 3D) et SMPLer-X (départ) restent utilisés.
#
# Avant : lancer la démo Uni-Sign (Uni-Sign\script\generer_avatar_videos_gaelle.ps1), qui crée les .pkl RTMW.
# À lancer depuis le dossier animics_LSQ, dans PowerShell :
#     .\scripts\generer_avatar_smplx_gaelle.ps1 -Phrases phrase_1
#     .\scripts\generer_avatar_smplx_gaelle.ps1                      # les 5 phrases (environ 10 min par phrase)
#     .\scripts\generer_avatar_smplx_gaelle.ps1 -ViTPose             # même chose avec ViTPose+, pour comparer
#     .\scripts\generer_avatar_smplx_gaelle.ps1 -Source mediapipe    # points 2D MediaPipe -> gaelle_mp_phrase_N
#         (avant : Uni-Sign\script\compare_mediapipe_rtmw.py puis mediapipe_to_unisign_pose.py ; MediaPipe bras,
#          HaMeR et SMPLer-X sont repris des avatars RTMW, seuls les points 2D de l'ajustement changent)
# Dernière étape : mains hors du cadre de la vidéo -> main au repos naturelle (fix_out_of_frame_hands.py) ;
# -SansCorrectionMains pour garder l'ajustement brut (toujours gardé dans gaelle_phrase_N_fitted.pkl).
# Sorties : D:\LSQ_ANIMATIONS\smplx\gaelle_phrase_N.pkl (lecteur SignAvatars), _fit.mp4, _check.png
#           D:\LSQ_ANIMATIONS\animics_json_smplx\gaelle_phrase_N.json (à glisser dans Animics ; sans la correction des mains)
param(
    [string[]] $Phrases  = @("phrase_1", "phrase_2", "phrase_3", "phrase_4", "phrase_5"),
    [string]   $VideoDir = "C:\Users\orily\OneDrive\Documents\CDRIN\Projet LSQ\enregistrements_gaelle\phrases",
    [string]   $PoseDir  = "",
    [ValidateSet("rtmw", "mediapipe")] [string] $Source = "rtmw",
    [switch]   $ViTPose,
    [switch]   $SansCorrectionMains,
    [switch]   $Force
)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
# avec powershell -File, "-Phrases a,b" arrive en une seule chaîne
$Phrases = @($Phrases | ForEach-Object { $_ -split "," } | Where-Object { $_ })
$py = ".venv\Scripts\python"
$A = "D:\LSQ_ANIMATIONS"
$videos = "$A\videos_gaelle"; $poses = "$A\unisign_pose"
New-Item -ItemType Directory -Force $videos, $poses | Out-Null
$uni = "C:\Users\orily\OneDrive\Documents\GitHub\LSQ\Uni-Sign\out\demo_gaelle"
if ($Source -eq "mediapipe") { $prefix = "gaelle_mp"; if (-not $PoseDir) { $PoseDir = "$uni\mediapipe\pose_unisign" } }
else { $prefix = "gaelle"; if (-not $PoseDir) { $PoseDir = "$uni\pose" } }

# Copies nommées <prefix>_phrase_N (le nom de chaque sortie), vidéo et pose Uni-Sign sous le même nom
$copies = @()
foreach ($p in $Phrases) {
    $nom = "${prefix}_$p"
    Copy-Item (Join-Path $VideoDir "$p.mp4") "$videos\$nom.mp4" -Force
    if (-not $ViTPose) {
        $pkl = Join-Path $PoseDir "$p.pkl"
        if (-not (Test-Path $pkl) -and $Source -eq "rtmw") { $pkl = Join-Path $VideoDir "pose\$p.pkl" }
        if (-not (Test-Path $pkl)) {
            if ($Source -eq "mediapipe") { throw "Pas de points MediaPipe pour $p : lancer d'abord Uni-Sign\script\compare_mediapipe_rtmw.py puis mediapipe_to_unisign_pose.py" }
            throw "Pas de pose Uni-Sign pour $p : lancer d'abord Uni-Sign\script\generer_avatar_videos_gaelle.ps1"
        }
        Copy-Item $pkl "$poses\$nom.pkl" -Force
        Write-Host "$p : points $Source $pkl"
    }
    # MediaPipe bras, HaMeR et SMPLer-X ne dépendent que de la vidéo : repris de gaelle_phrase_N s'ils existent
    if ($prefix -ne "gaelle") {
        $src = "gaelle_$p"
        foreach ($d in "animics_json", "animics_json_hamer") {
            if ((Test-Path "$A\$d\$src.json") -and -not (Test-Path "$A\$d\$nom.json")) { Copy-Item "$A\$d\$src.json" "$A\$d\$nom.json" }
        }
        $vit = if (Test-Path "$A\mmpose\${src}_vitpose.npz") { "$A\mmpose\${src}_vitpose.npz" } else { "$A\mmpose\$src.npz" }
        if ((Test-Path $vit) -and -not (Test-Path "$A\mmpose\$nom.npz")) { Copy-Item $vit "$A\mmpose\$nom.npz" }
        $sx = "$A\smplerx\$src\smplerx\smplx"
        if ((Test-Path $sx) -and -not (Test-Path "$A\smplerx\$nom\smplerx\smplx")) {
            New-Item -ItemType Directory -Force "$A\smplerx\$nom\smplerx" | Out-Null
            Copy-Item $sx "$A\smplerx\$nom\smplerx\smplx" -Recurse
        }
    }
    $copies += "$videos\$nom.mp4"
}

$opts = @("--video") + $copies
if (-not $ViTPose) { $opts += @("--unisign-pose", $poses) }
if ($Force) { $opts += "--force" }
$env:PYTHONIOENCODING = "utf-8"
& $py scripts\run_signavatars_pipeline.py @opts
if ($LASTEXITCODE -ne 0) { throw "Échec de run_signavatars_pipeline.py" }

$mots = @($Phrases | ForEach-Object { "${prefix}_$_" })
if ($SansCorrectionMains) { & $py scripts\fix_out_of_frame_hands.py @mots --undo }
else { & $py scripts\fix_out_of_frame_hands.py @mots }
if ($LASTEXITCODE -ne 0) { throw "Échec de fix_out_of_frame_hands.py" }

Write-Host "`nTerminé. Pour voir les avatars dans aitviewer (lecteur SignAvatars) :" -ForegroundColor Green
Write-Host "  .\scripts\voir_5_avatars_gaelle.ps1          (les 5 en vitrines)"
Write-Host "  .\scripts\voir_avatar_gaelle.ps1 -Phrase 1   (une seule phrase)"
