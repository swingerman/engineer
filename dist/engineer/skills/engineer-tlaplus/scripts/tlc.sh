#!/usr/bin/env bash
# Run TLC on a .tla spec. Downloads a pinned tla2tools.jar on first use.
# Usage: tlc.sh Spec.tla [Spec.cfg] [extra tlc args...]
set -euo pipefail

TLA_VERSION="1.7.4"
TLA_SHA256="936a262061c914694dfd669a543be24573c45d5aa0ff20a8b96b23d01e050e88"
JAR_DIR="$HOME/.tla2tools/$TLA_VERSION"
JAR="$JAR_DIR/tla2tools.jar"

if [ ! -f "$JAR" ]; then
  mkdir -p "$JAR_DIR"
  echo "Downloading tla2tools.jar (TLC model checker) to $JAR_DIR ..." >&2
  TMP="$JAR.part"
  curl -fsSL -o "$TMP" "https://github.com/tlaplus/tlaplus/releases/download/v$TLA_VERSION/tla2tools.jar"
  if [ "$(shasum -a 256 "$TMP" | cut -d' ' -f1)" != "$TLA_SHA256" ]; then
    rm -f "$TMP"; echo "tla2tools.jar checksum mismatch: refusing to run it" >&2; exit 1
  fi
  mv "$TMP" "$JAR"
fi

SPEC="${1:?usage: tlc.sh Spec.tla [Spec.cfg] [extra args...]}"
shift || true

CFG_ARG=""
if [ "${1:-}" ] && [[ "$1" == *.cfg ]]; then
  CFG_ARG="-config $1"
  shift
fi

java -XX:+UseParallelGC -cp "$JAR" tlc2.TLC $CFG_ARG "$@" "$SPEC"
