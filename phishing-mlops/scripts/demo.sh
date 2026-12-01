#!/usr/bin/env bash
# Démonstration de soutenance (≈ 8 min). Prérequis : make pipeline && make up
#   bash scripts/demo.sh             # enchaîne tout
#   PAUSE=1 bash scripts/demo.sh     # attend Entrée entre les étapes (oral)
#   RETRAIN=1 bash scripts/demo.sh   # réentraîne réellement les challengers (≈ 2 min) au lieu d'afficher les rapports
set -uo pipefail
cd "$(dirname "$0")/.."
API=${API:-http://localhost:8000}
PY=${PY:-.venv/bin/python}
export MLFLOW_DISABLE_AGENT_HINT=1

step() { printf '\n\033[1;36m━━ %s\033[0m\n' "$*"; [ "${PAUSE:-0}" = 1 ] && read -r -p "(Entrée)" _ || true; }
post() { curl -s -X POST "$API$1" -H 'Content-Type: application/json' -d "$2"; echo; }
jqp() { $PY -c "import json,sys; d=json.load(sys.stdin); print(json.dumps($1, indent=1, ensure_ascii=False))"; }

step "1. Modèle servi : traçabilité registre -> API"
curl -s "$API/model-info" | jqp "{k: d[k] for k in ('model_name','version','run_id','quality_gate','gate_warnings','data_sha256','feature_version','reference_metrics')}"

step "2. Cas nominal : prédiction + feedback"
R=$(post /predict '{"url":"http://secure-login.paypa1-account.com/verify/signin.php?id=88231"}'); echo "$R"
PID=$(echo "$R" | $PY -c "import json,sys; print(json.load(sys.stdin)['prediction_id'])")
post /predict '{"url":"https://www.wikipedia.org"}'
post /feedback "{\"prediction_id\":\"$PID\",\"true_label\":\"phishing\",\"source\":\"soc-analyst\"}" | jqp "{k: d[k] for k in ('accepted','correct')}"

step "3. Échec contrôlé n°1 : données invalides -> 422 (contrat d'API), compteur Prometheus"
post /predict '{"url":"ftp://files.example.com/a"}'
post /predict '{"url":"not a url"}'
curl -s "$API/metrics" | grep '^phishing_api_invalid_input_total'

step "4. Scénario STABLE : 600 URL du test + feedback"
$PY scripts/simulate_traffic.py --api "$API" --scenario stable --n 600
$PY -m mlops.feedback.analyze --tag stable --since "$($PY -c "import json; print(json.load(open('reports/monitoring/scenario_stable.json'))['started_at'])")"

step "5. Scénario DÉGRADÉ : pages légitimes profondes (artefact connu du dataset) -> dérive + FPR"
$PY scripts/simulate_traffic.py --api "$API" --scenario degraded --n 600
$PY -m mlops.feedback.analyze --tag degraded --since "$($PY -c "import json; print(json.load(open('reports/monitoring/scenario_degraded.json'))['started_at'])")"
echo "Alertes Prometheus actives (attendre ~30 s si vide) :"
sleep 20
curl -s localhost:9090/api/v1/alerts | $PY -c "import json,sys; [print(' -', a['labels']['alertname'], a['state']) for a in json.load(sys.stdin)['data']['alerts']]" || echo "(Prometheus indisponible)"

step "6. Échec contrôlé n°2 : challenger LR -> Quality Gate FAIL -> non enregistré"
if [ "${RETRAIN:-0}" = 1 ]; then $PY -m mlops.lifecycle.challenger --name lr_baseline --model-type logistic_regression; fi
grep -E "Quality Gate|❌" reports/lifecycle/challengers/lr_baseline/validation_report.md
cat reports/lifecycle/challengers/lr_baseline/promotion_decision.md

step "7. Non-promotion : challenger RF léger -> gate PASS mais gain insuffisant -> REJECT"
if [ "${RETRAIN:-0}" = 1 ]; then $PY -m mlops.lifecycle.challenger --name rf_light_demo --set n_estimators=60 --set max_depth=16 --apply; fi
cat reports/lifecycle/challengers/rf_light/promotion_decision.md

step "8. Réversibilité : dérogation (v2 promue à la main) puis ROLLBACK vers v1"
V2=$($PY -c "import json; print(json.load(open('reports/lifecycle/challengers/rf_light/promotion_decision.json'))['challenger_version'])")
make -s manual-promote VERSION="$V2" API="$API"
curl -s "$API/model-info" | jqp "{'version servie': d['version']}"
make -s rollback API="$API"
curl -s "$API/model-info" | jqp "{'version servie': d['version']}"

step "9. Journal de décisions (5 dernières)"
tail -n 5 reports/lifecycle/decision_log.jsonl | $PY -c "import json,sys; [print(' -', (r:=json.loads(l))['ts'], r['kind'], r['decision'], '|', '; '.join(r['reasons'])[:110]) for l in sys.stdin]"
