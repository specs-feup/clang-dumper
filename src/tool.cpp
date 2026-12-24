#include <clang/Tooling/CommonOptionsParser.h>
#include <clang/Tooling/Tooling.h>

#include "Clang/ClangAst.h"
#include "ResourceDir.h"
#include "llvm/Support/InitLLVM.h"
#include "llvm/Support/Signals.h"
#include "llvm/Support/TargetSelect.h"


// Globally defined, or parser might not catch it
static llvm::cl::OptionCategory MyToolCategory("my-tool options");
static llvm::cl::opt<int> UserIdOption("id", llvm::cl::cat(MyToolCategory));
static llvm::cl::opt<int> UserSystemHeaderThresholdOption(
        "system-header-threshold", llvm::cl::cat(MyToolCategory));


int main(int argc, const char *argv[]) {

  llvm::InitLLVM X(argc, argv);

  // Register the native target's MC subsystem and asm parser. The build only
  // links the host-arch backend archives, and nothing else triggers their
  // registration: without this, plain parsing works but anything needing the
  // MC layer (e.g. MS-style inline assembly) fails with
  // "(no targets are registered)".
  llvm::InitializeNativeTarget();
  llvm::InitializeNativeTargetAsmPrinter();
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

  DumpResources::init(UserIdOption.getValue(),
                      UserSystemHeaderThresholdOption.getValue());
  // init() buffers llvm::errs(), where LLVM also prints the stack trace of a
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
