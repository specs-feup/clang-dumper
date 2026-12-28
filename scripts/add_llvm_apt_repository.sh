#!/usr/bin/env bash
# Adds LLVM's own apt repository for the version in llvm-version.env. Ubuntu does not package every
# LLVM version for each of its releases.
set -euo pipefail

source "$(dirname "${BASH_SOURCE[0]}")/../llvm-version.env"
source /etc/os-release

key=/usr/share/keyrings/apt.llvm.org.asc
curl -fsSL --proto '=https' --retry 3 https://apt.llvm.org/llvm-snapshot.gpg.key | sudo tee "${key}" > /dev/null
echo "deb [signed-by=${key}] https://apt.llvm.org/${VERSION_CODENAME}/ llvm-toolchain-${VERSION_CODENAME}-${LLVM_VERSION} main" |
  sudo tee /etc/apt/sources.list.d/llvm.list
sudo apt-get update
