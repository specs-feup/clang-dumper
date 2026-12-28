// Runs the WebAssembly tool as if it were the native one:
//   node run_wasm.mts <clang-dumper.mjs> <tool arguments...>
// The tool only sees this repository, at its own path, so the include package
// has to be extracted inside it. Paths must be absolute.
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

interface ClangDumper {
  FS: {
    mkdirTree(path: string): void;
    mount(type: object, options: { root: string }, mountPoint: string): void;
    filesystems: { NODEFS: object };
  };
  callMain(args: string[]): number;
}

const [loader, ...args] = process.argv.slice(2);
const { default: createDumper }: { default: () => Promise<ClangDumper> } =
  await import(pathToFileURL(resolve(loader)).href);
const { FS, callMain } = await createDumper();

const root = resolve(import.meta.dirname, "..");
FS.mkdirTree(root);
FS.mount(FS.filesystems.NODEFS, { root }, root);
process.exitCode = callMain(args);
