# Building

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --target tool plugin --parallel
```

The CMakeLists.txt has two targets, `plugin` and `tool`; pass one or both to
`cmake --build build --target ...` to select what to build.

The target `tool` has been successfully built in Ubuntu and macOS (Apple
silicon). Windows executables are cross-compiled from Linux.

## Dependencies

**Python3 is required to build this project**

```sh
source llvm-version.env

# Required for all targets
sudo apt install python3 clang-${LLVM_VERSION} libclang-${LLVM_VERSION}-dev llvm-${LLVM_VERSION}-dev zlib1g-dev libxml2-dev

# Required for building the stand-alone tool
sudo apt install libpolly-${LLVM_VERSION}-dev libedit-dev libzstd-dev

# Required for Linux-hosted Windows cross builds
sudo apt install curl dpkg lld-${LLVM_VERSION} llvm-${LLVM_VERSION}-tools rsync tar zstd
```

## Windows Cross Builds

Windows builds are produced from Linux only. The Windows plugin is not built.

```sh
scripts/setup_windows_cross_sdk.sh
scripts/build_windows_cross.sh
scripts/package_includes.sh windows arm64 dist/clang-dumper-windows-arm64-includes.zip
scripts/package_includes.sh windows x86_64 dist/clang-dumper-windows-x86_64-includes.zip
```

The scripts build:

```text
build-win-arm64/tool.exe
build-win-x86_64/tool.exe
```

The produced executables are statically linked against LLVM/Clang and the
MinGW/LLVM runtime libraries. They should only import Windows system/UCRT DLLs.

The MSYS2 package archives used by cross builds are pinned in
`llvm-version.env` and retrieved from the
[Windows builds SDKs](https://github.com/specs-feup/clang-dumper/releases/tag/windows-build-sdks)
release. To add a new immutable SDK version, place its required archives in
`.deps/msys2-sdk-downloads/`, update the package-version settings and
`WINDOWS_SDK_ASSET` in `llvm-version.env`, then run:

```sh
scripts/create_windows_cross_sdk_bundle.sh
```

Copy the resulting SHA-256 into `WINDOWS_SDK_SHA256`, then publish with
`scripts/publish_windows_cross_sdk_bundle.sh`. Existing asset names are never
overwritten.

## Include Packages

Release builds also publish include packages for each supported OS/architecture.
The packages contain the target system and compiler headers plus an `entrypoints.json`
file, an ordered array of Clang flag and directory pairs:

```json
[["-isystem", "libcxx"], ["-iframework", "Frameworks"]]
```

Consumers should disable default includes with `-nostdinc` and pass every pair in
order, resolving each directory against the archive root. The flag is `-isystem`
or `-iframework`; order matters for `#include_next`.

OpenMP and Clang builtin headers are included.

Linux packages the `/usr/include` files of the libstdc++ development package selected
by Clang and `opencl-clhpp-headers`, plus their installed `Depends` and
`Pre-Depends`, resolved recursively with `apt-cache`. Clang's resource headers,
including OpenMP, are copied separately.
Windows SDK setup records the MinGW, winpthreads, libc++ and OpenMP package inventories.
The `licenses` directory in the Linux and Windows archives holds the license files of
the packages that provide the headers.
macOS uses SDK system headers and the public headers of each framework, laid out as
`Name.framework/Headers` with nested frameworks in `Name.framework/Frameworks`.
The SDK's `Versions` directories and symlinks are not packaged. CI checks that
Accelerate preprocesses. Clang 18 still rejects newer SDK constructs in vecLib,
including `__builtin_verbose_trap`.
Set `LLVM_PREFIX`, `LIBOMP_PREFIX` and `SDKROOT` as in CI.

CI runs the parser tests with the extracted bundle, default includes disabled
and the flags from `entrypoints.json`.

| Platform | C library | C++ library |
|---|---|---|
| Linux | glibc (`/usr/include`) | libstdc++ (distro GCC headers) |
| macOS | Apple SDK (`SDKROOT`) | libc++ (bundled LLVM prefix) |
| Windows | MinGW-w64 (MSYS2 `clang64`/`clangarm64` sysroot) | libc++ (`-stdlib=libc++`) |

```sh
scripts/package_includes.sh linux x64 dist/clang-dumper-linux-x64-includes.zip
scripts/package_includes.sh linux arm64 dist/clang-dumper-linux-arm64-includes.zip

scripts/package_includes.sh macos arm64 dist/clang-dumper-macos-arm64-includes.zip

scripts/package_includes.sh windows arm64 dist/clang-dumper-windows-arm64-includes.zip
scripts/package_includes.sh windows x86_64 dist/clang-dumper-windows-x86_64-includes.zip
```
