#include <clang/Tooling/CommonOptionsParser.h>
#include <clang/Tooling/Tooling.h>

#include "Clang/ClangAst.h"
#include "ResourceDir.h"
#include "llvm/Support/InitLLVM.h"
#include "llvm/Support/Signals.h"
#include "llvm/Support/TargetSelect.h"

#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif

// Globally defined, or parser might not catch it
static llvm::cl::OptionCategory MyToolCategory("my-tool options");
static llvm::cl::opt<int> UserIdOption("id", llvm::cl::cat(MyToolCategory));
static llvm::cl::opt<int> UserSystemHeaderThresholdOption(
        "system-header-threshold", llvm::cl::cat(MyToolCategory));


int main(int argc, const char *argv[]) {

  llvm::InitLLVM X(argc, argv);

#ifdef _WIN32
  // The dump is written to stderr, which Windows opens in text mode: it adds a
  // "\r" before each "\n". Source text copied from a file with "\r\n" line
  // breaks would then have "\r\r\n", which readers take as two line breaks.
  _setmode(_fileno(stderr), _O_BINARY);
#endif

  // MS-style inline assembly needs the native target's MC layer and asm parser,
  // or it fails with "(no targets are registered)". Nothing else registers them.
  // Do not use llvm::InitializeNativeTarget(): it also links LLVM's code
  // generator and optimizer, a large part of the binary, and the dumper never
  // generates code.
  LLVM_NATIVE_TARGETINFO();
  LLVM_NATIVE_TARGETMC();
  llvm::InitializeNativeTargetAsmParser();

  auto OptionsParser =
      clang::tooling::CommonOptionsParser::create(argc, argv, MyToolCategory);

  if (auto E = OptionsParser.takeError()) {
    llvm::errs() << "Problem with division " << llvm::toString(std::move(E))
                 << "\n";
    return 1;
  }

  clang::tooling::ClangTool Tool((*OptionsParser).getCompilations(),
                                 (*OptionsParser).getSourcePathList());
  Tool.appendArgumentsAdjuster(clava::getResourceDirFallbackAdjuster());
#ifdef __EMSCRIPTEN__
  // Emscripten's stderr always claims to be a terminal, so Clang would color
  // its diagnostics and break their lines
  Tool.appendArgumentsAdjuster(clang::tooling::getInsertArgumentAdjuster(
      {"-fno-color-diagnostics", "-fmessage-length=0"},
      clang::tooling::ArgumentInsertPosition::BEGIN));
#endif

  DumpResources::init(UserIdOption.getValue(),
                      UserSystemHeaderThresholdOption.getValue());
  // The dump buffers llvm::errs(), where LLVM also prints the stack trace of a
  // crash. Stop buffering then, or the trace is lost, and on macOS possibly the
  // end of the dump too: only there, LLVM's own crash handler does not flush.
  // A flush is not enough on Windows, which prints the trace after this handler.
  llvm::sys::AddSignalHandler([](void *) { llvm::errs().SetUnbuffered(); },
                              nullptr);

  int returnValue =
      Tool.run(clang::tooling::newFrontendActionFactory<DumpAstAction>().get());

  DumpResources::finish();

  return returnValue;
}
