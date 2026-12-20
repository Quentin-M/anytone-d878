#!/bin/sh
# run.sh stock|IMAGE SCENARIO[,SCENARIO...] [v]     v = full trace.   GHIDRA_PROJECT=<dir> picks another project copy.
cd "$(dirname "$0")/.." || exit 1
IMG=$1; SC=$2; V=$3; PROJ=${GHIDRA_PROJECT:-work/ghidra}; . ./tools/env.sh
case $IMG in stock|/*) ;; *) IMG="$PWD/$IMG" ;; esac
"$GHIDRA_HEADLESS" "$PWD/$PROJ" fw400 -process fw400.bin -noanalysis -readOnly \
  -scriptPath "$PWD/bench" -postScript FwBench.java "$IMG" "$PWD/firmware/fw400.bin" "$PWD/work/ram_init.bin" "$SC" $V 2>&1 \
  | sed -n 's/^.*FwBench.java> //p; /ERROR/p; /Exception/p; /error:/p' | sed 's/ (GhidraScript) *$//'
