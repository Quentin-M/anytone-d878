# Finds Ghidra's headless launcher. Set GHIDRA_HEADLESS yourself if it lives elsewhere.
if [ -z "$GHIDRA_HEADLESS" ]; then
  GHIDRA_HEADLESS=$(command -v ghidra-analyzeHeadless || command -v analyzeHeadless || ls -d /nix/store/*-ghidra-1[2-9]*/bin/ghidra-analyzeHeadless 2>/dev/null | tail -1)
fi
[ -x "$GHIDRA_HEADLESS" ] || { echo "Ghidra 12.2 or later not found: set GHIDRA_HEADLESS" >&2; exit 1; }
