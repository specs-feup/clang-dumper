# Updating LLVM/Clang

The dumper supports one LLVM major version at a time, set in `llvm-version.env`. There are no
`#if LLVM_VERSION_MAJOR` checks: change the code to the new API and let CMake reject other versions.

## 1. Versions

Change `llvm-version.env`:

- `LLVM_VERSION` is the major version. Linux (apt) and macOS (Homebrew) use whichever minor
  release their package has, so they can differ from the other platforms.
- `LLVM_RELEASE` is the full version, for Windows and WebAssembly.
- The `MSYS2_*` values are package versions in <https://repo.msys2.org/mingw/clang64/>. Every
  package must exist there and in `clangarm64`.
- `MSYS2_LLVM_PACKAGE_RELEASE` is the build number of all LLVM packages, such as `1` in `20.1.8-1`.
  MSYS2 rebuilds only some of them, so the first build is the only one that every package has.
- `EMSCRIPTEN_VERSION` must be able to compile the LLVM version. Try it with
  `scripts/build_wasm.sh` or let CI do it.

MSYS2 deletes old packages, so open the pull request while the release is recent. CI then publishes
the new SDKs (see [Cross-Build SDKs](../README.md#cross-build-sdks)) and they stay available.

MSYS2 also renames and splits packages, so an old name stops getting new versions. For example, `openmp` is now
`llvm-openmp`, and `headers-git`, `crt-git` and `winpthreads-git` lost their `-git`.

If a package is missing, the last URL that `scripts/create_windows_sdk.sh` prints shows which one.
Change its name in both places in that script: the package list, and the `case` that records which
headers to package. Without the second one, the headers are left out of the include package and
nothing fails until it is tested.

If CMake says that a file of the SDK does not exist, it moved to another package. For example, some
files of `llvm` are now in `llvm-tools`.

Then search the repository for the old version number.

## 2. Separate Clang's changes from everything else

The expected outputs contain system header positions, so they also change when the headers do. To
see only what Clang changed, run both versions in containers with the same headers:

1. Build one Ubuntu image per LLVM version with the packages from the README. Use the Ubuntu version
   and the libstdc++ version of the CI runners. `ubuntu-24.04` runners have `libstdc++-14-dev`,
   which the plain image does not.
2. Build the dumper from `master` with the old version. Package the includes and run the tests as
   the `linux` job in `build.yml` does. Everything must pass, otherwise the container differs from CI.
3. Do the same for the new version. Every difference now comes from Clang.

Explain each difference before you update an expected file. IDs are numbered in order of appearance,
so one new node renumbers the rest: replace `ADDR_[0-9]+` with a constant before you diff.

Look closely at strings. Clava copies type names, qualifiers and template names to the code it
generates. `template_names.cpp` tests the ones that Clang 19 changed.

## 3. Expected outputs

`test/run_tests.py` uses the first file that exists:

1. `test/expected-platforms/<platform>/`, for example `windows-arm64`
2. `test/expected-platforms/<system>/`, for example `windows`: outputs that all architectures of a
   system share
3. `test/expected/`: the Linux output, and any other that matches it

A file in `expected-platforms` always wins, so an outdated one there hides a correct shared one.

### Update them from CI

CI uploads the unprocessed output of every test on each platform, even when the tests pass. It is
deleted after a day.

```sh
gh run download <run> -n raw-test-outputs-linux-x64 -D raw/linux-x64

# Shared files: overwrite the ones that differ
python3 test/replay_outputs.py --raw-output-dir raw/linux-x64/tool --failure-output-dir test/expected

# Then the other systems: write the ones that differ from the shared files
python3 test/replay_outputs.py --raw-output-dir raw/macos-arm64/tool \
  --write-platform-baselines macos --prune-platform-baselines
python3 test/replay_outputs.py --raw-output-dir raw/windows-x86_64/tool \
  --write-platform-baselines windows --prune-platform-baselines
```

Windows x86_64 runs a few tests that ARM64 does not, so use its output for `windows`.

Finally check every capture, including `plugin`, with only `--raw-output-dir`. The tool and the
plugin must have the same output. If they differ, that is a bug and not a new expected file.

### CUDA

CI does not run the `.cu` tests. Their expected files use the headers of Ubuntu 24.04's
`nvidia-cuda-toolkit` (CUDA 12.0), so install it in the container and add
`--enable-cuda --extra-clang-arg=--cuda-path=/usr`.

## 4. When CI fails

| Artifact | Content |
|---|---|
| `failed-test-outputs-<platform>` | Output of each failed test, normalized like the expected files. Diff it with the file that the log names. |
| `raw-test-outputs-<platform>` | Unprocessed output of every test and `_manifest.json` with the settings of the run. |

Both have a `tool` directory and, except on Windows, a `plugin` one. The log ends each failure with
the file it used, such as `(windows baseline)` or `(shared baseline)`.

To change the normalization in `test/run_tests.py`, download the raw outputs once and repeat this
after each change. It needs neither a build nor CI:

```sh
python3 test/replay_outputs.py --raw-output-dir raw/macos-arm64/tool --failure-output-dir failures
```

## 5. Known changes in later versions

- **Clang 21** prints `template` correctly
  ([llvm-project#133610](https://github.com/llvm/llvm-project/pull/133610)), so
  `removeRepeatedTemplate()` can go. The same change removes
  `NestedNameSpecifier::TypeSpecWithTemplate`, which `ClangNodes.cpp` and
  `ChildrenVisitorExtras.cpp` use.
- **Clang 22** removes `ElaboratedType`
  ([llvm-project#147835](https://github.com/llvm/llvm-project/pull/147835)). Clava depends on that
  node, so plan this update together with Clava.
