#!/usr/bin/env bash
# Version of one component = hash of the source that goes into its image.
set -euo pipefail
if [ "$1" = frontend ]; then
  paths="HEAD:frontend"
else
  paths="HEAD:services/$1 HEAD:services/common HEAD:services/Dockerfile HEAD:services/requirements.txt"
fi
revs=$(git rev-parse $paths)
echo "src-$(echo "$revs" | sha256sum | cut -c1-16)"
