#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "${ROOT_DIR}/scripts/load_llvm_version.sh"
load_llvm_version "${ROOT_DIR}/llvm-version.env"
source "${ROOT_DIR}/scripts/windows_sdk_packages.sh"

DOWNLOAD_DIR="${ROOT_DIR}/.deps/msys2-sdk-downloads"
SDK_BUNDLE_DIR="${ROOT_DIR}/.deps/windows-sdk-bundles"
HOST_TOOLS_DIR="${ROOT_DIR}/.deps/host-tools"

mkdir -p "${DOWNLOAD_DIR}" "${SDK_BUNDLE_DIR}" "${HOST_TOOLS_DIR}/bin"

download_sdk_bundle() {
  local bundle="${SDK_BUNDLE_DIR}/${WINDOWS_SDK_ASSET}"
  local url="https://github.com/specs-feup/clang-dumper/releases/download/${WINDOWS_SDK_RELEASE_TAG}/${WINDOWS_SDK_ASSET}"

  if [[ -z "${WINDOWS_SDK_SHA256}" ]]; then
    echo "WINDOWS_SDK_SHA256 is required in llvm-version.env" >&2
    exit 1
  fi

  if [[ ! -f "${bundle}" ]]; then
    curl -fL --retry 3 "${url}" -o "${bundle}"
  fi
  echo "${WINDOWS_SDK_SHA256}  ${bundle}" | sha256sum --check --status
  tar -xf "${bundle}" -C "${DOWNLOAD_DIR}"
  (
    cd "${DOWNLOAD_DIR}"
    sha256sum --check SHA256SUMS
  )
}

setup_lld() {
  if command -v ld.lld >/dev/null 2>&1; then
    ln -sf "$(command -v ld.lld)" "${HOST_TOOLS_DIR}/bin/ld.lld"
    return
  fi

  if command -v "ld.lld-${CLANG_VERSION}" >/dev/null 2>&1; then
    ln -sf "$(command -v "ld.lld-${CLANG_VERSION}")" "${HOST_TOOLS_DIR}/bin/ld.lld"
    return
  fi

  local apt_dir="${ROOT_DIR}/.deps/apt-downloads"
  mkdir -p "${apt_dir}" "${HOST_TOOLS_DIR}/lld-${CLANG_VERSION}"
  (
    cd "${apt_dir}"
    apt-get download "lld-${CLANG_VERSION}"
  )
  dpkg-deb -x "${apt_dir}"/lld-"${CLANG_VERSION}"_*_amd64.deb "${HOST_TOOLS_DIR}/lld-${CLANG_VERSION}"
  ln -sf "../lld-${CLANG_VERSION}/usr/bin/ld.lld-${CLANG_VERSION}" "${HOST_TOOLS_DIR}/bin/ld.lld"
}

setup_msys2_sdk() {
  local repo="$1"
  local triplet="$2"
  local root="${ROOT_DIR}/.deps/msys2-${repo}-${CLANG_VERSION}"
  local archive file
  mkdir -p "${root}"
  : > "${root}/runtime-headers.txt"

  while IFS= read -r archive; do
    file="${DOWNLOAD_DIR}/${archive}"
    if [[ ! -f "${file}" ]]; then
      download_sdk_bundle
    fi
    # Record runtime package members during extraction.
    case "${archive}" in
      *-headers-git-*|*-crt-git-*|*-winpthreads-git-*|*-libc++-*|*-openmp-*)
        tar -I zstd -xvf "${file}" -C "${root}" >> "${root}/runtime-headers.txt" ;;
      *) tar -I zstd -xf "${file}" -C "${root}" ;;
    esac
  done < <(msys2_sdk_archives "${triplet}")
}

if [[ $# -eq 0 ]]; then
  set -- arm64 x86_64
fi

setup_lld

for target in "$@"; do
  case "${target}" in
    arm64)
      setup_msys2_sdk clangarm64 aarch64
      ;;
    x86_64)
      setup_msys2_sdk clang64 x86_64
      ;;
    *)
      echo "Unknown Windows SDK target: ${target}" >&2
      exit 1
      ;;
  esac
done
