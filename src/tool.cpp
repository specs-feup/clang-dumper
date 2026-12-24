#include <clang/Tooling/CommonOptionsParser.h>
#include <clang/Tooling/Tooling.h>

#include "Clang/ClangAst.h"
#include "ResourceDir.h"
#include "llvm/Support/InitLLVM.h"
#include "llvm/Support/TargetSelect.h"


// Globally defined, or parser might not catch it
static llvm::cl::OptionCategory MyToolCategory("my-tool options");
static llvm::cl::opt<int> UserIdOption("id", llvm::cl::cat(MyToolCategory));
static llvm::cl::opt<int> UserSystemHeaderThresholdOption(
        "system-header-threshold", llvm::cl::cat(MyToolCategory));


int main(int argc, const char *argv[]) {

  llvm::InitLLVM X(argc, argv);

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

  DumpResources::init(UserIdOption.getValue(),
                      UserSystemHeaderThresholdOption.getValue());

  int returnValue =
      Tool.run(clang::tooling::newFrontendActionFactory<DumpAstAction>().get());

  DumpResources::finish();

  return returnValue;
}
