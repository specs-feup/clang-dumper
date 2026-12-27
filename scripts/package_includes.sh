#!/usr/bin/env bash
# Packages the minimal include roots for one platform/architecture into a zip.
#
# Usage: package_includes.sh <platform> <arch> <output-zip>
#   platform: linux | macos | windows
#   arch:     x64 | arm64 (linux); arm64 (macos); arm64 | x86_64 (windows)
set -euo pipefail

cd "$(dirname "$0")/.."
source scripts/load_llvm_version.sh
load_llvm_version llvm-version.env
exec python3 scripts/package_includes.py "$@"
