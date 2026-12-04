#!/usr/bin/env sh
# Serve the production standalone build exactly as the Docker image does.
set -e
cd "$(dirname "$0")/.."
rm -rf .next/standalone/.next/static .next/standalone/public
cp -r .next/static .next/standalone/.next/static
[ -d public ] && cp -r public .next/standalone/public
PORT="${PORT:-3000}" HOSTNAME="${HOSTNAME:-0.0.0.0}" exec node .next/standalone/server.js
