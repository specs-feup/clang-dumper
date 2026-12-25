// Runs the WebAssembly tool as if it were the native one:
//   node run_wasm.mjs <clang-dumper-wasm.mjs> <tool arguments...>
// The host's /usr and this repository are visible at their own paths, so the
// tool finds the same headers as a native build. Input paths must be absolute.
import { readFileSync, writeSync } from "node:fs";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

const [loader, ...args] = process.argv.slice(2);
const { default: createDumper } = await import(pathToFileURL(resolve(loader)));
const binary = new WebAssembly.Module(readFileSync(loader.replace(/\.mjs$/, ".wasm")));

// Turns the byte-at-a-time callbacks of the tool into larger writes
function output(fd) {
  const buffer = new Uint8Array(1 << 16);
  let size = 0;
  const flush = () => {
    for (let start = 0; start < size; ) {
      start += writeSync(fd, buffer, start, size - start);
    }
    size = 0;
  };
  const write = (byte) => {
    buffer[size++] = byte;
    if (size === buffer.length) flush();
  };
  return { write, flush };
}

const stdout = output(1);
const stderr = output(2);
const dumper = await createDumper({
  stdout: stdout.write,
  stderr: stderr.write,
  instantiateWasm(imports, done) {
    done(new WebAssembly.Instance(binary, imports), binary);
    return {};
  },
});

for (const root of ["/usr", resolve(import.meta.dirname, "..")]) {
  dumper.FS.mkdirTree(root);
  dumper.FS.mount(dumper.FS.filesystems.NODEFS, { root }, root);
}

try {
  process.exitCode = dumper.callMain(args);
} finally {
  stdout.flush();
  stderr.flush();
}
