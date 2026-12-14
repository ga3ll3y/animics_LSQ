# Génère l'avatar des 5 phrases de test (Projet LSQ/enregistrements_gaelle/phrases/phrases.txt)
# À lancer depuis le dossier animics_LSQ, dans PowerShell, avec le venv Windows d'animics_LSQ :
#     .\scripts\generer_5_phrases_avatar.ps1            # version MediaPipe (rapide)
#     .\scripts\generer_5_phrases_avatar.ps1 -Smplx     # version SMPL-X (meilleure, ~3 min GPU par signe la première fois)
# Sorties : D:\LSQ_ANIMATIONS\avatar\phrase_1.glb ... phrase_5.glb (+ .bvhe), une animation par signe, et une capture par signe.
param([switch]$Smplx, [double]$Gap = 0.3)

$py = ".venv\Scripts\python"
$phrases = @{
  "phrase_1" = "bonjour je-me-moi sourd-sourde tu-toi entendant-entendante nom"
  "phrase_2" = "pardon comprendre non parler ecrire oui"
  "phrase_3" = "hier rue auto arreter voir peur"
  "phrase_4" = "aujourdhui malade mal maison famille appeler"
  "phrase_5" = "maintenant attendre pourquoi venir ou merci"
}
$mots = ($phrases.Values -join " ").Split(" ") | Select-Object -Unique

# 1. Animics servi localement (fermé à la fin)
$server = Start-Process -PassThru -WindowStyle Hidden $py -ArgumentList "-m", "http.server", "8000"
Start-Sleep -Seconds 2
try {
  # 2. Données d'animation de chaque signe (les signes déjà extraits sont réutilisés)
  if ($Smplx) {
    & $py scripts\run_signavatars_pipeline.py @mots
    $env:LSQ_JSON_DIR = "D:\LSQ_ANIMATIONS\animics_json_smplx"
  } else {
    $manquants = $mots | Where-Object { -not (Test-Path "D:\LSQ_ANIMATIONS\animics_json\$_.json") }
    if ($manquants) { & $py scripts\extract_lsq_animics.py @manquants }
  }
  # 3. Une animation enchaînée par phrase
  foreach ($nom in ($phrases.Keys | Sort-Object)) {
    Write-Host "===== $nom : $($phrases[$nom])"
    & $py scripts\generate_lsq_avatar.py @($phrases[$nom].Split(" ")) --gap $Gap --sequence-name $nom
  }
} finally {
  Stop-Process -Id $server.Id -ErrorAction SilentlyContinue
  Remove-Item Env:\LSQ_JSON_DIR -ErrorAction SilentlyContinue
}
Write-Host "Terminé : D:\LSQ_ANIMATIONS\avatar\phrase_*.glb"
