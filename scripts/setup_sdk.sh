#!/usr/bin/env bash
# Puts the libraries for a cross build in .deps/<sdk>-sdk:
#   setup_sdk.sh <windows-arm64|windows-x86_64|wasm> [--publish]
#
# They come from the build-sdks release. If it does not have them yet, this creates them with
# create_<windows|wasm>_sdk.sh. The file name has the LLVM version and a hash of the other settings,
# so changing any of them gives a new file and never replaces one.
#
# --publish only makes sure that the release has the SDK. CI runs it before the cross builds.
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
source scripts/load_llvm_version.sh
load_llvm_version llvm-version.env

sdk="$1"
publish="${2:-}"
case "${sdk}" in
  windows-arm64 | windows-x86_64)
    create=(scripts/create_windows_sdk.sh "${sdk#windows-}")
    settings="$("${create[@]}" --list)"
    ;;
  wasm)
    create=(scripts/create_wasm_sdk.sh)
    settings="${EMSCRIPTEN_VERSION} $(grep -v '^ *#' "${create[0]}")"
    ;;
  *)
    echo "Unknown SDK: ${sdk}" >&2
    exit 1
    ;;
esac
name="${sdk}-sdk-llvm-${LLVM_RELEASE}-$(sha256sum <<< "${settings}" | cut -c1-8)"
url="https://github.com/specs-feup/clang-dumper/releases/download/build-sdks/${name}.tar.zst"
dir=".deps/${sdk}-sdk"

if [[ -z "${publish}" && -f "${dir}/name.txt" && "$(<"${dir}/name.txt")" == "${name}" ]]; then
  exit 0
fi

# Tries again for a minute, also after a 404: GitHub can return one for a file uploaded just before
http_status() {
  curl -fsIL --proto '=https' --retry 4 --retry-delay 15 --retry-all-errors -o /dev/null -w '%{http_code}' "${url}" || true
}
status="$(http_status)"
if [[ -n "${publish}" && "${status}" == 200 ]]; then
  echo "${name} is already published"
  exit 0
fi

rm -rf "${dir}"
mkdir -p "${dir}"
case "${status}" in
  200) curl -fL --proto '=https' --retry 3 "${url}" | tar -I zstd -x -C "${dir}" ;;
  404)
    echo "Creating ${name}"
    "${create[@]}" "${dir}"
    ;;
  *)
    echo "Cannot check ${url}: HTTP status ${status}" >&2
    exit 1
    ;;
esac

if [[ -n "${publish}" ]]; then
  tar -C "${dir}" --owner=0 --group=0 --numeric-owner -cf - . | zstd -19 -T0 -qfo ".deps/${name}.tar.zst"
  # Another run may have published the same SDK in the meantime
  gh release upload build-sdks ".deps/${name}.tar.zst" --repo specs-feup/clang-dumper || [[ "$(http_status)" == 200 ]]
fi
echo "${name}" > "${dir}/name.txt"
