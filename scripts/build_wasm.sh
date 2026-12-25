#!/usr/bin/env bash
# Builds build-wasm/clang-dumper-wasm.{mjs,wasm}. Run scripts/setup_wasm_sdk.sh first.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "${ROOT_DIR}/scripts/load_llvm_version.sh"
load_llvm_version "${ROOT_DIR}/llvm-version.env"

LLVM_BUILD_DIR="${ROOT_DIR}/.deps/llvm-wasm/build"

# The enums do not depend on the target: like CI, take them from the host's
# LLVM headers
if [[ "${SKIP_ENUM_GENERATION:-OFF}" != ON ]]; then
  (
    cd "${ROOT_DIR}"
    python3 -m clang_enums "/usr/lib/llvm-${LLVM_VERSION}/lib/cmake/llvm" src/
  )
fi

# shellcheck source=/dev/null
EMSDK_QUIET=1 source "${ROOT_DIR}/.deps/emsdk-${EMSCRIPTEN_VERSION}/emsdk_env.sh"

emcmake cmake -S "${ROOT_DIR}" -B "${ROOT_DIR}/build-wasm" \
  -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_CXX_FLAGS_RELEASE="-O2 -DNDEBUG" \
  -DLLVM_DIR="${LLVM_BUILD_DIR}/lib/cmake/llvm" \
  -DClang_DIR="${LLVM_BUILD_DIR}/lib/cmake/clang" \
  -DSKIP_ENUM_GENERATION=ON

cmake --build "${ROOT_DIR}/build-wasm" --target tool -j"$(nproc)"
