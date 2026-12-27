#!/usr/bin/env bash
# Ask Render to deploy one image tag to every service. Needs IMAGES=ghcr.io/<owner>/<repo>
# and one HOOK_<SERVICE> variable per service. Usage: render_deploy.sh <tag>
set -euo pipefail
for s in product inventory machine quality scheduling production frontend; do
  var="HOOK_${s^^}"
  image=$(python3 -c 'import sys,urllib.parse; print(urllib.parse.quote(sys.argv[1], safe=""))' "$IMAGES/$s:$1")
  curl --fail --silent --show-error --output /dev/null -X POST "${!var}&imgURL=$image"
  echo "deploy requested: $s:$1"
done
