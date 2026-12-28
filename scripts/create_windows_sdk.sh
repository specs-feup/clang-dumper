#!/usr/bin/env bash
# Downloads the MSYS2 packages of a Windows SDK and extracts them; used by setup_sdk.sh:
#   create_windows_sdk.sh <arm64|x86_64> <directory>
#   create_windows_sdk.sh <arm64|x86_64> --list
# MSYS2 deletes old packages, so this only works while the versions in llvm-version.env are recent.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "${ROOT_DIR}/scripts/load_llvm_version.sh"
load_llvm_version "${ROOT_DIR}/llvm-version.env"

case "$1" in
  arm64) repo=clangarm64 prefix=mingw-w64-clang-aarch64 ;;
  x86_64) repo=clang64 prefix=mingw-w64-clang-x86_64 ;;
esac

packages=()
for package in llvm llvm-libs clang clang-libs clang-tools-extra compiler-rt libc++ libunwind lld; do
  packages+=("${package}-${LLVM_RELEASE}-${MSYS2_LLVM_PACKAGE_RELEASE}")
done
for package in headers-git crt-git winpthreads-git; do
  packages+=("${package}-${MSYS2_MINGW_PACKAGE_RELEASE}")
done
packages+=(
  "zlib-ng-compat-${MSYS2_ZLIB_NG_RELEASE}"
  "zstd-${MSYS2_ZSTD_RELEASE}"
  "llvm-openmp-${MSYS2_OPENMP_RELEASE}"
)

if [[ "$2" == --list ]]; then
  printf '%s\n' "${packages[@]}"
  exit
fi

downloads="${ROOT_DIR}/.deps/msys2-packages"
mkdir -p "${downloads}"
for package in "${packages[@]}"; do
  file="${downloads}/${prefix}-${package}-any.pkg.tar.zst"
  if [[ ! -f "${file}" ]]; then
    url="https://repo.msys2.org/mingw/${repo}/$(basename "${file}")"
    echo "Downloading ${url}"
    curl -fsSL --proto '=https' --retry 3 -o "${file}.part" "${url}"
    mv "${file}.part" "${file}"
  fi
  # scripts/package_includes.py packages the headers of these
  case "${package}" in
    headers-git-* | crt-git-* | winpthreads-git-* | libc++-* | llvm-openmp-*)
      tar -I zstd -xvf "${file}" -C "$2" >> "$2/runtime-headers.txt" ;;
    *) tar -I zstd -xf "${file}" -C "$2" ;;
  esac
done
