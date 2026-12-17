#!/usr/bin/env bash
set -euo pipefail

RELEASE_NAME="webapp"
CHART_DIR="./helm/webapp"
NAMESPACE="kp4cgq"

if ! command -v helm >/dev/null 2>&1; then
  echo "Error: Helm is not installed."
  exit 1
fi

echo "Deploying/upgrading Helm release '${RELEASE_NAME}' in namespace '${NAMESPACE}'..."
helm upgrade --install "${RELEASE_NAME}" "${CHART_DIR}" \
  --namespace "${NAMESPACE}" \
  --create-namespace

echo ""
echo "Helm release status:"
helm status "${RELEASE_NAME}" -n "${NAMESPACE}"