#!/usr/bin/env bash
# One-off: re-embed the whole vault, not just what changed. Use after a sync
# problem has left notes missing from the index. Runs the same job as the
# hourly CronJob with `--full` added; watch it with
#   kubectl logs -f job/vault-sync-full
set -euo pipefail
kubectl delete job vault-sync-full --ignore-not-found
kubectl create job vault-sync-full --from=cronjob/vault-sync --dry-run=client -o json \
  | python3 -c '
import json, sys
job = json.load(sys.stdin)
job["spec"]["template"]["spec"]["containers"][0]["command"] = ["python", "sync.py", "--full"]
json.dump(job, sys.stdout)' \
  | kubectl apply -f -
