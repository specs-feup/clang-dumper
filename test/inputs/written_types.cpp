// Different ways to write a type. Clava generates it as it was written, so the dump must have the
// keyword and the qualifier, such as "struct" and "ns::" in "struct ns::S".
namespace ns {
struct S {
    int field;
};
enum class E { A };
typedef S Typedef;
using Alias = const S *;
template <typename T> struct Box {
    using value_type = T;
    Box *self; // The class name inside its own template
    T value;
    Box(T value) : self(this), value(value) {}
};
namespace {
template <typename T> struct Hidden {
    Hidden *next; // Also in an anonymous namespace
};
} // namespace
} // namespace ns

ns::Hidden<int> hidden;
struct ns::S withKeyword;
ns::S withQualifier;
::ns::S withGlobalQualifier;
enum ns::E enumWithKeyword;
ns::Typedef typedefWithQualifier;
ns::Alias aliasWithQualifier;
ns::Box<ns::S> *templateWithQualifier;
ns::Box deduced(1);
ns::Box<int>::value_type memberWithQualifier; // The only use of value_type

using ns::Box;
using ns::S;
S withoutQualifier;
Box<S> *templateWithoutQualifier;

struct {
    int field;
} unnamed;

template <typename T> struct Dependent : T {
    using typename T::Member;
    Member member;
    typename T::type type;
    typename T::template Template<int> specialization;
};

// Clang 22 has its own types for these, "__size_t" and "__ptrdiff_t"
auto size = sizeof(int);
auto difference = &withQualifier - &withGlobalQualifier;
