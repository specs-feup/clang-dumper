#!/usr/bin/env bash
# Builds the LLVM/Clang libraries that the WebAssembly tool links and packs them in dist/.
# Only needed when the LLVM or Emscripten version changes. See the README to publish the result.
set -euo pipefail

source "$(dirname "${BASH_SOURCE[0]}")/setup_emscripten.sh"

work="${ROOT_DIR}/.deps/llvm-wasm-build"
mkdir -p "${work}/src" "${ROOT_DIR}/dist"
source_name="llvm-project-${LLVM_RELEASE}.src"
curl -fL --proto '=https' --retry 3 \
  "https://github.com/llvm/llvm-project/releases/download/llvmorg-${LLVM_RELEASE}/${source_name}.tar.xz" |
  tar -xJ -C "${work}/src" --strip-components=1 "${source_name}"/{llvm,clang,cmake,third-party}

# The Linux x64 target makes the dumps match the native Linux x64 tool.
# LLVM uses setjmp, which needs the same mechanism as the dumper's -fwasm-exceptions.
# LLVM also builds native table generators: Make builds them twice at once and fails, so this
# needs Ninja, and LLVM 18 misses a <cstdint> include for GCC 15.
emcmake cmake -S "${work}/src/llvm" -B "${work}/build" -G Ninja \
  -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_INSTALL_PREFIX="${work}/${WASM_LLVM}" \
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
cmake --build "${work}/build"
cmake --install "${work}/build"

# License files of everything that ends up in the tool, for scripts/package_tool.py
licenses="${work}/${WASM_LLVM}/share/licenses"
emscripten="${EMSDK_DIR}/upstream/emscripten"
find "${work}/src/llvm/LICENSE.TXT" "${work}/src/llvm/lib" "${emscripten}/LICENSE" "${emscripten}/system/lib" \
  -type f \( -name 'LICENSE*' -o -name 'COPYRIGHT*' \) | while read -r path; do
  install -Dm644 "${path}" "${licenses}/$(basename "$(dirname "${path}")")/$(basename "${path}")"
done

# Unused setting with a path on this machine
sed -i '/LLVM_DEFAULT_EXTERNAL_LIT/d' "${work}/${WASM_LLVM}/lib/cmake/llvm/LLVMConfig.cmake"
tar -C "${work}" --owner=0 --group=0 --numeric-owner -cf - "${WASM_LLVM}" | zstd -19 -T0 -qfo "${ROOT_DIR}/dist/${WASM_LLVM}.tar.zst"
