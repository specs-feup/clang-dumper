# Building

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --target tool plugin --parallel
```

The CMakeLists.txt has two targets, `plugin` and `tool`; pass one or both to
`cmake --build build --target ...` to select what to build.

The target `tool` has been successfully built in Ubuntu and macOS (Apple
silicon). Windows executables and the WebAssembly tool are cross-compiled from
Linux.

## Dependencies

**Python3 is required to build this project**

```sh
source llvm-version.env

# Ubuntu 24.04 does not have this LLVM version
scripts/add_llvm_apt_repository.sh

# Required for all targets
sudo apt install python3 clang-${LLVM_VERSION} libclang-${LLVM_VERSION}-dev llvm-${LLVM_VERSION}-dev zlib1g-dev libxml2-dev

# Required for building the stand-alone tool
sudo apt install libpolly-${LLVM_VERSION}-dev libedit-dev libzstd-dev

# Required for packaging releases
sudo apt install zstd

# Required for Linux-hosted Windows cross builds
sudo apt install curl lld-${LLVM_VERSION} llvm-${LLVM_VERSION}-tools zstd

# Required for WebAssembly builds, along with Node.js 24 to run the tests
sudo apt install curl git zstd
```

## Windows Cross Builds

Windows builds are produced from Linux only. The Windows plugin is not built.

```sh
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

## WebAssembly Build

```sh
scripts/build_wasm.sh
```

This installs Emscripten, gets the LLVM libraries built with it, and builds
`build-wasm/clang-dumper.mjs` and `clang-dumper.wasm`. To test them, extract
`clang-dumper-linux-x64-includes.tar.zst` to `test-includes` and run:

```sh
python3 test/run_tests.py --path build-wasm/clang-dumper.mjs --baseline-platform linux-x64 --include-root test-includes
```

Releases have both files in `clang-dumper-wasm-wasm32.tar.zst`. Keep them in the same
directory. They work in Node.js and in browsers, on any CPU:

```js
import createDumper from "./clang-dumper.mjs";

const { FS, callMain } = await createDumper(); // a new instance for each run
FS.writeFile("/input.c", "int x;");
const exitCode = callMain(["/input.c", "--", "-nostdinc"]); // the native tool's arguments
```

The tool only sees Emscripten's in-memory file system. Node.js can add real directories
with `FS.mount`, as `test/run_wasm.mts` does. The code is parsed for
`x86_64-unknown-linux-gnu`, so use the Linux x64 include package. `createDumper` accepts
[Emscripten's options](https://emscripten.org/docs/api_reference/module.html), for
example to capture the output. If Clang crashes, `callMain` throws.

## Cross-Build SDKs

The Windows and WebAssembly builds link LLVM libraries for their target. The build scripts get
them with `scripts/setup_sdk.sh`, from the
[build SDKs](https://github.com/specs-feup/clang-dumper/releases/tag/build-sdks) release.

To update an SDK, change its versions in `llvm-version.env` and open a pull request from a branch
of this repository. CI creates and publishes the new SDK before the builds. The Windows ones take
minutes and the WebAssembly one about 90 minutes, because it compiles LLVM. To try it first, run the
build script: it creates the SDK locally, which for WebAssembly also needs `ninja-build` and
`xz-utils`.

Never delete an SDK from the release. MSYS2 removes old packages, so a Windows SDK cannot be
created again later.

## Updating LLVM

See [Updating LLVM/Clang](docs/updating-llvm.md). It also explains how to update the expected test
outputs from CI and how to read the files that CI uploads when tests fail.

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
macOS uses the open source Darwin headers in Homebrew's `zig@0.16` package, without
`launch.h`, `simd` and `xpc`, which have no open source license.
Apple's frameworks cannot be redistributed; code that uses them needs an installed SDK.
Set `LLVM_PREFIX` and `SDKROOT` as in CI. The SDK only provides the search order.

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

Each native platform has two `.tar.zst` archives: the executable, named `clang-dumper` or
`clang-dumper.exe`, and the headers. Both have a `licenses` directory with the license
files of what they contain. For the executable, `scripts/package_tool.py` finds them from
the libraries that were linked into it, and fails if one has none. The WebAssembly archive
holds the loader, the binary and their `licenses`.

## License Checks

`scripts/release_report.py` checks whether we may ship the licenses in the archives:

- Header packages may contain any open source license.
- Executables may contain permissive licenses. Others need a reviewed entry in
  `licenses/accepted.toml`, with the reason why we can ship them.
- Anything without a known license needs an entry too.

On pull requests, CI keeps one comment that says whether something needs a decision and
how licenses, download sizes and on-disk sizes changed since the latest release. The job
fails until the decision is made, and so does a release.
