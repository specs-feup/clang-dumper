/**
 * EXTRA Visitors
 */

#include "../Clang/ClangNodes.h"
#include "../ClangAstDumper/ClangAstDumper.h"

void ClangAstDumper::VisitNestedNameSpecifierChildren(
    NestedNameSpecifier qualifier) {

    switch (qualifier.getKind()) {
    case NestedNameSpecifier::Kind::Namespace:
        VisitDeclTop(qualifier.getAsNamespaceAndPrefix().Namespace);
        break;
    case NestedNameSpecifier::Kind::Type:
        VisitTypeTop(qualifier.getAsType());
        break;
    case NestedNameSpecifier::Kind::MicrosoftSuper:
        VisitDeclTop(qualifier.getAsMicrosoftSuper());
        break;
    case NestedNameSpecifier::Kind::Global:
    case NestedNameSpecifier::Kind::Null:
        break;
    }
}
