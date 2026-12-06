#!/usr/bin/env bash
# Rebuilds frontend/fundflow3d.bundle.js from frontend/src/fundflow3d.js (Three.js r187, MIT).
# Needs Node and network access to the npm registry. The bundle is committed, so production needs no build step.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
work="$(mktemp -d)"
cp "$here/frontend/src/fundflow3d.js" "$work/ff.js"
cd "$work"
npm init -y >/dev/null
npm install --silent three@0.187.0 esbuild@0.28.2
npx esbuild ff.js --bundle --minify --format=esm --target=es2019 --legal-comments=eof --outfile="$here/frontend/fundflow3d.bundle.js"
rm -rf "$work"
