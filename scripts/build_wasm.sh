#!/usr/bin/env bash
# Builds build-wasm/clang-dumper.{mjs,wasm}, downloading what it needs to .deps/.
set -euo pipefail

source "$(dirname "${BASH_SOURCE[0]}")/setup_emscripten.sh"

"${ROOT_DIR}/scripts/setup_sdk.sh" wasm
llvm="${ROOT_DIR}/.deps/wasm-sdk"

emcmake cmake -S "${ROOT_DIR}" -B "${ROOT_DIR}/build-wasm" \
  -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_CXX_FLAGS_RELEASE="-O2 -DNDEBUG" \
  -DLLVM_DIR="${llvm}/lib/cmake/llvm" \
  -DClang_DIR="${llvm}/lib/cmake/clang" \
  -DSKIP_ENUM_GENERATION="${SKIP_ENUM_GENERATION:-OFF}"
cmake --build "${ROOT_DIR}/build-wasm" --target tool -j"$(nproc)"
