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

# Required for all targets
sudo apt install python3 clang-${LLVM_VERSION} libclang-${LLVM_VERSION}-dev llvm-${LLVM_VERSION}-dev zlib1g-dev libxml2-dev

# Required for building the stand-alone tool
sudo apt install libpolly-${LLVM_VERSION}-dev libedit-dev libzstd-dev

# Required for Linux-hosted Windows cross builds
sudo apt install curl dpkg lld-${LLVM_VERSION} llvm-${LLVM_VERSION}-tools rsync tar zstd

# Required for WebAssembly builds, along with Node.js 20.11 or later to run the tests
sudo apt install curl git ninja-build xz-utils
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

## WebAssembly Build

```sh
scripts/setup_wasm_sdk.sh
scripts/build_wasm.sh
python3 test/run_tests.py --path build-wasm/clang-dumper-wasm.mjs --baseline-platform linux-x64
```

The first script installs Emscripten and builds the LLVM/Clang libraries from
source, under `.deps/`. That build is slow, but only runs again when the LLVM or
Emscripten version in `llvm-version.env` changes; delete `.deps/llvm-wasm` after
editing its flags. CI caches the libraries.

Releases include two files that only work together. Take both from the same
release and keep their names, since the loader looks for the binary next to it:

- `clang-dumper-wasm.mjs`: ES module loader (`wasm-loader` in the release manifest)
- `clang-dumper-wasm.wasm`: binary (`wasm-binary` in the release manifest)

They run in Node and in browser module workers. The target is
`x86_64-unknown-linux-gnu`, so use the headers in
`clang-dumper-linux-x64-includes.zip`:

```js
import createDumper from "./clang-dumper-wasm.mjs";

// Compile once and reuse for every run
const binary = await WebAssembly.compileStreaming(fetch("clang-dumper-wasm.wasm"));

async function dump(source, headers, includeDirs) {
  const stderr = [];
  const dumper = await createDumper({
    stdout: () => {},
    stderr: (byte) => stderr.push(byte), // one byte at a time
    instantiateWasm(imports, done) {
      WebAssembly.instantiate(binary, imports).then((instance) => done(instance, binary));
      return {};
    },
  });

  // Absolute path -> contents, from the include package
  for (const [path, contents] of headers) {
    dumper.FS.mkdirTree(path.slice(0, path.lastIndexOf("/")));
    dumper.FS.writeFile(path, contents);
  }
  dumper.FS.writeFile("/input.cpp", source);

  // Same arguments and exit code as the native tool. includeDirs are the paths
  // in entrypoints.txt, in order, under the folder the headers were written to.
  const exitCode = dumper.callMain([
    "-id=1", "-system-header-threshold=1", "/input.cpp", "--",
    "-nostdinc", "-nostdinc++", ...includeDirs.flatMap((dir) => ["-isystem", dir]),
  ]);
  return { exitCode, dump: new TextDecoder().decode(new Uint8Array(stderr)) };
}
```

Create a new instance for each run, because the dumper keeps global state, as a
process does. If Clang crashes, `callMain` throws and the dump may be incomplete.

## Include Packages

Release builds also publish include packages for each supported OS/architecture.
The packages contain the minimal copied include roots plus an `entrypoints.txt`
file. Consumers should pass each path listed in `entrypoints.txt`, in order, as
an include root relative to the archive root.

OpenMP headers are included when available.

Each package ships the headers reported by `clang++ -E -x c++ - -v` for that platform, plus the OpenMP `omp.h` when found:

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

# Creating 'include' packages

Clava ships with pre-assembled stdlibc/c++ for several OS (Windows, Linux and macOS).
For non-Windows packages, choose a reference system, install Clang in the same version as the dumper, and check which include folders Clang uses for C++:

```
clang++ -E -x c++ - -v </dev/null
```

Then, starting with a new, empty folder, copy each include folder to this folder, following the order by which it is listed, and creating folders that also follow this order:

```
01-libcxx
02-libc
...
```

Finally, zip this folder. The copied include folders should appear in the root of the zip
