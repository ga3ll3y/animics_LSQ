# Génère l'avatar directement à partir des 5 vidéos test de Gaëlle (capture de mouvement : l'avatar recopie ses gestes).
# N'utilise AUCUNE vidéo du dictionnaire, contrairement à generer_5_phrases_avatar.ps1 (qui enchaîne les signes du dictionnaire).
# À lancer depuis le dossier animics_LSQ, dans PowerShell, avec le venv Windows :
#     .\scripts\generer_avatar_videos_gaelle.ps1
#     .\scripts\generer_avatar_videos_gaelle.ps1 -Headed      # pour voir le navigateur
# Sorties : D:\LSQ_ANIMATIONS\avatar\gaelle_video_phrase_1.glb ... _5.glb (+ une capture .png par phrase)
#           D:\LSQ_ANIMATIONS\avatar\gaelle_video_5_phrases.glb (les 5 phrases enchaînées)
param([switch]$Headed, [double]$Gap = 1.0)

$py = ".venv\Scripts\python"
$src = "C:\Users\orily\OneDrive\Documents\CDRIN\Projet LSQ\enregistrements_gaelle\phrases"
$dst = "D:\LSQ_ANIMATIONS\videos_gaelle"
New-Item -ItemType Directory -Force -Path $dst | Out-Null

# 1. Copies renommées (évite d'écraser les phrase_*.glb faits à partir du dictionnaire)
$noms = @()
foreach ($i in 1..5) {
  $nom = "gaelle_video_phrase_$i"
  Copy-Item "$src\phrase_$i.mp4" "$dst\$nom.mp4" -Force
  $noms += $nom
}

# 2. Extraction MediaPipe de chaque vidéo -> D:\LSQ_ANIMATIONS\animics_json\gaelle_video_phrase_N.json
& $py scripts\extract_lsq_animics.py --video @($noms | ForEach-Object { "$dst\$_.mp4" })

# 3. Animics servi localement, puis animation de l'avatar (fermé à la fin)
$server = Start-Process -PassThru -WindowStyle Hidden $py -ArgumentList "-m", "http.server", "8000"
Start-Sleep -Seconds 2
try {
  $opts = @("--gap", $Gap, "--sequence-name", "gaelle_video_5_phrases")
  if ($Headed) { $opts += "--headed" }
  & $py scripts\generate_lsq_avatar.py @noms @opts
} finally {
  Stop-Process -Id $server.Id -ErrorAction SilentlyContinue
}
Write-Host "Terminé : D:\LSQ_ANIMATIONS\avatar\gaelle_video_phrase_*.glb et gaelle_video_5_phrases.glb"
