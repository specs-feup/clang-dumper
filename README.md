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

# Required for packaging releases
sudo apt install zstd

# Required for Linux-hosted Windows cross builds
sudo apt install curl dpkg lld-${LLVM_VERSION} llvm-${LLVM_VERSION}-tools rsync tar zstd
```

## Windows Cross Builds

Windows builds are produced from Linux only. The Windows plugin is not built.

```sh
scripts/setup_windows_cross_sdk.sh
scripts/build_windows_cross.sh
scripts/package_includes.sh windows arm64 dist/clang-dumper-windows-arm64-includes.tar.zst
scripts/package_includes.sh windows x86_64 dist/clang-dumper-windows-x86_64-includes.tar.zst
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
[["-cxx-isystem", "libcxx"], ["-idirafter", "clang"]]
```

Consumers should disable default includes with `-nostdinc` and pass every pair in
order, resolving each directory against the archive root. Packaging asks Clang for its
default search order and the flags reproduce it: C++ headers are hidden from C, and the
user's `-isystem` directories come first.

OpenMP and Clang builtin headers are included.

Linux packages the `/usr/include` files of the libstdc++ development package selected
by Clang and `opencl-clhpp-headers`, plus their installed `Depends` and
`Pre-Depends`, resolved recursively with `apt-cache`. Clang's resource headers,
including OpenMP, are copied separately.
Windows SDK setup records the MinGW, winpthreads, libc++ and OpenMP package inventories.
The `licenses` directory in each archive holds the license files of
the packages that provide the headers.
macOS uses the open source Darwin headers that Zig publishes, at the commit pinned in
`scripts/package_includes.py`, without `launch.h`, `simd` and `xpc`, which have no open
source license. `licenses/darwin-headers.txt` lists the license notice of every header.
Apple's frameworks cannot be redistributed; code that uses them needs an installed SDK.
Set `LLVM_PREFIX`, `LIBOMP_PREFIX` and `SDKROOT` as in CI. The SDK only provides the search order.

CI runs the parser tests with the extracted bundle, default includes disabled
and the flags from `entrypoints.json`.

| Platform | C library | C++ library |
|---|---|---|
| Linux | glibc (`/usr/include`) | libstdc++ (distro GCC headers) |
| macOS | Darwin headers from Zig | libc++ (bundled LLVM prefix) |
| Windows | MinGW-w64 (MSYS2 `clang64`/`clangarm64` sysroot) | libc++ (`-stdlib=libc++`) |

```sh
scripts/package_includes.sh linux x64 dist/clang-dumper-linux-x64-includes.tar.zst
scripts/package_includes.sh linux arm64 dist/clang-dumper-linux-arm64-includes.tar.zst

scripts/package_includes.sh macos arm64 dist/clang-dumper-macos-arm64-includes.tar.zst

scripts/package_includes.sh windows arm64 dist/clang-dumper-windows-arm64-includes.tar.zst
scripts/package_includes.sh windows x86_64 dist/clang-dumper-windows-x86_64-includes.tar.zst
```

## Release Archives

Each platform has two `.tar.zst` archives: the executable, named `clang-dumper` or
`clang-dumper.exe`, and the headers. Both have a `licenses` directory with the license
files of what they contain. For the executable, `scripts/package_tool.py` finds them from
the libraries that were linked into it, and fails if one has none.

## License Checks

`scripts/licenses.py` decides whether we may ship the licenses in the archives:

- Header packages may contain any open source license.
- Executables may contain permissive licenses. Others need a reviewed entry in
  `licenses/accepted.toml`, with the reason why we can ship them.
- Anything without a known license needs an entry too.

On pull requests, CI keeps one comment that says whether something needs a decision and
how licenses, download sizes and on-disk sizes changed since the latest release. The job
fails until the decision is made, and so does a release.
