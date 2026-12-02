#!/usr/bin/env bash
# Teste TOUTES les routes de l'API réelle (Docker ou make serve), une par une, avec le code HTTP attendu.
#   bash scripts/test_api_live.sh                 # API sur http://localhost:8000
#   API=http://localhost:8001 bash scripts/test_api_live.sh
# Code retour 0 si tout est conforme, 1 sinon.
set -uo pipefail
API=${API:-http://localhost:8000}
OK=0; KO=0
J='Content-Type: application/json'

# check <description> <code attendu> <méthode> <route> [corps JSON]
check() {
  local desc=$1 want=$2 method=$3 route=$4 body=${5:-}
  local args=(-s -o /tmp/api_body.$$ -w '%{http_code}' -X "$method" "$API$route")
  [ -n "$body" ] && args+=(-H "$J" -d "$body")
  local got; got=$(curl "${args[@]}")
  if [ "$got" = "$want" ]; then OK=$((OK + 1)); printf '  \033[32m✔\033[0m %-3s %-24s %-48s -> %s\n' "$method" "$route" "$desc" "$got"
  else KO=$((KO + 1)); printf '  \033[31m✘\033[0m %-3s %-24s %-48s -> %s (attendu %s)\n' "$method" "$route" "$desc" "$got" "$want"
       head -c 300 /tmp/api_body.$$; echo; fi
}
field() { python3 -c "import json,sys; print(json.load(open('/tmp/api_body.$$'))$1)"; }

echo "API testée : $API"
echo "── Santé et traçabilité"
check "API vivante, modèle chargé"                 200 GET  /health
check "version, run MLflow, gate, hash des données" 200 GET  /model-info
check "documentation OpenAPI (Swagger)"             200 GET  /docs

echo "── Prédiction"
check "URL de phishing"                             200 POST /predict '{"url":"http://secure-login.paypa1-account.com/verify/signin.php?id=1"}'
PID=$(field "['prediction_id']"); echo "     -> is_phishing=$(field "['is_phishing']") proba=$(field "['phishing_probability']") version=$(field "['model_version']")"
check "URL légitime"                                200 POST /predict '{"url":"https://www.wikipedia.org"}'
echo "     -> is_phishing=$(field "['is_phishing']") proba=$(field "['phishing_probability']")"
check "lot de 3 URL"                                200 POST /predict/batch '{"urls":["example.com","https://www.github.com","http://192.168.0.4/paypal/update.php"]}'

echo "── Entrées invalides (contrat d'API)"
check "texte qui n'est pas une URL"                 422 POST /predict '{"url":"not a url"}'
check "URL vide"                                    422 POST /predict '{"url":""}'
check "schéma ftp:// refusé"                        422 POST /predict '{"url":"ftp://files.example.com/a"}'
check "hôte sans domaine (localhost)"               422 POST /predict '{"url":"http://localhost/x"}'
check "URL de plus de 2048 caractères"              422 POST /predict "{\"url\":\"http://a.com/$(printf 'x%.0s' $(seq 1 2100))\"}"
check "champ url manquant"                          422 POST /predict '{}'
check "url de type nombre"                          422 POST /predict '{"url":123}'
check "lot vide"                                    422 POST /predict/batch '{"urls":[]}'
check "lot de 101 URL (max 100)"                    422 POST /predict/batch "{\"urls\":[$(printf '"a.com",%.0s' $(seq 1 100))\"a.com\"]}"

echo "── Feedback"
check "vraie étiquette acceptée"                    200 POST /feedback "{\"prediction_id\":\"$PID\",\"true_label\":\"phishing\",\"source\":\"test\"}"
check "2e retour sur la même prédiction"            409 POST /feedback "{\"prediction_id\":\"$PID\",\"true_label\":\"legitimate\"}"
check "prediction_id inconnu"                       404 POST /feedback '{"prediction_id":"inconnu","true_label":"phishing"}'
check "étiquette invalide"                          422 POST /feedback "{\"prediction_id\":\"$PID\",\"true_label\":\"peut-etre\"}"

echo "── Monitoring"
check "dérive + décision de réentraînement"         200 GET  /monitoring/drift
check "performance en ligne vs référence"           200 GET  /monitoring/performance
check "métriques Prometheus"                        200 GET  /metrics
grep -q "phishing_model_predictions_total" /tmp/api_body.$$ && echo "     -> métriques phishing_* présentes"

echo "── Administration"
check "rechargement à chaud du modèle"              200 POST /admin/reload '{}'
check "remise à zéro de la fenêtre de dérive"       200 POST /admin/reset-monitoring '{}'
check "route inexistante"                           404 GET  /nexiste-pas

rm -f /tmp/api_body.$$
echo
echo "Résultat : $OK conformes, $KO non conformes"
[ "$KO" -eq 0 ]
