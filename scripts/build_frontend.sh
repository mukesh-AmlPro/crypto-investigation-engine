#!/usr/bin/env bash
# Rebuilds the Three.js bundles (Three.js r187, MIT) from their sources:
#   frontend/src/fundflow3d.js  -> frontend/fundflow3d.bundle.js  (public home page demo)
#   frontend/src/flowgraph3d.js -> frontend/flowgraph3d.bundle.js (investigation canvas 3D view)
#   frontend/src/hero3d.js      -> frontend/hero3d.bundle.js      (home page hero and sign-in panel)
# Needs Node and network access to the npm registry. The bundles are committed, so production needs no build step.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
work="$(mktemp -d)"
cp "$here/frontend/src/fundflow3d.js" "$work/ff.js"
cp "$here/frontend/src/flowgraph3d.js" "$work/fg.js"
cp "$here/frontend/src/hero3d.js" "$work/h3.js"
cd "$work"
npm init -y >/dev/null
npm install --silent three@0.187.0 esbuild@0.28.2
npx esbuild ff.js --bundle --minify --format=esm --target=es2019 --legal-comments=eof --outfile="$here/frontend/fundflow3d.bundle.js"
npx esbuild fg.js --bundle --minify --format=esm --target=es2019 --legal-comments=eof --outfile="$here/frontend/flowgraph3d.bundle.js"
npx esbuild h3.js --bundle --minify --format=esm --target=es2019 --legal-comments=eof --outfile="$here/frontend/hero3d.bundle.js"
rm -rf "$work"
