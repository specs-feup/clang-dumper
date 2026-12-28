#!/usr/bin/env bash
# Installs Emscripten and builds the LLVM/Clang libraries the WebAssembly tool
# links, both under .deps/. The LLVM build is slow and is skipped when
# .deps/llvm-wasm is already complete; CI caches that directory.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "${ROOT_DIR}/scripts/load_llvm_version.sh"
load_llvm_version "${ROOT_DIR}/llvm-version.env"

EMSDK_DIR="${ROOT_DIR}/.deps/emsdk-${EMSCRIPTEN_VERSION}"
LLVM_WASM_DIR="${ROOT_DIR}/.deps/llvm-wasm"
# The versions the libraries were built with; written when the build completes
STAMP="${LLVM_WASM_DIR}/versions.txt"
VERSIONS="llvm ${LLVM_RELEASE}, emscripten ${EMSCRIPTEN_VERSION}"

if [[ ! -d "${EMSDK_DIR}" ]]; then
  git clone --quiet --depth 1 --branch "${EMSCRIPTEN_VERSION}" \
    https://github.com/emscripten-core/emsdk.git "${EMSDK_DIR}"
fi
"${EMSDK_DIR}/emsdk" install "${EMSCRIPTEN_VERSION}"
"${EMSDK_DIR}/emsdk" activate "${EMSCRIPTEN_VERSION}"

if [[ -f "${STAMP}" && "$(<"${STAMP}")" == "${VERSIONS}" ]]; then
  echo "Using the LLVM libraries in ${LLVM_WASM_DIR}"
  exit 0
fi

rm -rf "${LLVM_WASM_DIR}"
mkdir -p "${LLVM_WASM_DIR}/src"

archive="${ROOT_DIR}/.deps/llvm-project-${LLVM_RELEASE}.src.tar.xz"
if [[ ! -f "${archive}" ]]; then
  curl -fL --proto '=https' --retry 3 -o "${archive}" \
    "https://github.com/llvm/llvm-project/releases/download/llvmorg-${LLVM_RELEASE}/$(basename "${archive}")"
fi
echo "${LLVM_SOURCE_SHA256}  ${archive}" | sha256sum --check
prefix="llvm-project-${LLVM_RELEASE}.src"
tar -xf "${archive}" -C "${LLVM_WASM_DIR}/src" --strip-components=1 \
  "${prefix}"/{llvm,clang,cmake,third-party}

# shellcheck source=/dev/null
EMSDK_QUIET=1 source "${EMSDK_DIR}/emsdk_env.sh"

# The Linux x64 target makes the dumps match clang-dumper-linux-x64.
# LLVM's CrashRecoveryContext uses setjmp, which has to use the same mechanism
# as the exceptions of the dumper (-fwasm-exceptions).
# The table generators run during the build, so LLVM also builds native ones.
# LLVM 18 misses an include of <cstdint> that GCC 15 and later need.
emcmake cmake -S "${LLVM_WASM_DIR}/src/llvm" -B "${LLVM_WASM_DIR}/build" -G Ninja \
  -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_C_FLAGS="-sSUPPORT_LONGJMP=wasm" \
  -DCMAKE_CXX_FLAGS="-sSUPPORT_LONGJMP=wasm" \
  -DCMAKE_C_FLAGS_RELEASE="-O2 -DNDEBUG" \
  -DCMAKE_CXX_FLAGS_RELEASE="-O2 -DNDEBUG" \
  -DLLVM_ENABLE_PROJECTS=clang \
  -DLLVM_TARGETS_TO_BUILD=X86 \
  -DLLVM_HOST_TRIPLE=x86_64-unknown-linux-gnu \
  -DLLVM_DEFAULT_TARGET_TRIPLE=x86_64-unknown-linux-gnu \
  -DLLVM_ENABLE_THREADS=OFF \
  -DLLVM_ENABLE_ZLIB=OFF \
  -DLLVM_ENABLE_ZSTD=OFF \
  -DLLVM_ENABLE_LIBXML2=OFF \
  -DLLVM_ENABLE_TERMINFO=OFF \
  -DLLVM_ENABLE_LIBEDIT=OFF \
  -DLLVM_INCLUDE_TESTS=OFF \
  -DLLVM_INCLUDE_BENCHMARKS=OFF \
  -DLLVM_INCLUDE_EXAMPLES=OFF \
  -DLLVM_INCLUDE_DOCS=OFF \
  -DLLVM_BUILD_TOOLS=OFF \
  -DCLANG_INCLUDE_TESTS=OFF \
  -DCLANG_BUILD_TOOLS=OFF \
  -DCLANG_ENABLE_STATIC_ANALYZER=OFF \
  -DCLANG_ENABLE_ARCMT=OFF \
  -DCROSS_TOOLCHAIN_FLAGS_NATIVE="-DCMAKE_CXX_FLAGS=-include cstdint"
cmake --build "${LLVM_WASM_DIR}/build" \
  --target clangTooling LLVMX86AsmParser LLVMX86Desc LLVMX86Info

# Keep only what the dumper build and scripts/package_tool.py read: archives,
# headers, CMake packages and license files
rm -rf "${LLVM_WASM_DIR}/build/NATIVE"
find "${LLVM_WASM_DIR}" -type f \
  ! -name '*.a' ! -path '*/include/*' ! -path '*/cmake/*' \
  ! -name 'LICENSE*' ! -name 'COPYRIGHT*' -delete
find "${LLVM_WASM_DIR}" -type d -empty -delete
echo "${VERSIONS}" > "${STAMP}"
