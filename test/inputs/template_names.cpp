// Clava generates "std::vector<int>" from a qualifier and a template name that are dumped
// separately, so the name must not repeat the qualifier. It copies types such as decltypes and
// functions as they are printed, so they must be valid C++.
namespace ns {
template <typename T> struct Box {
    template <typename U> struct Rebind {
        using type = Box<U>;
        static int count();
    };
    template <typename U> using Alias = Box<U>;
};
} // namespace ns

using ns::Box;

template <template <typename> class C = Box> struct Holder {
    C<int> value;
};

template <typename T> struct Dependent {
    typename T::template Rebind<char>::type rebound;
    typename T::template Alias<char> alias;
    const typename ns::Box<T>::template Rebind<char>::type nested;
};

ns::Box<int> qualified;
Box<int> imported;
Holder<> byDefault;
Holder<ns::Box> byName;
Dependent<ns::Box<int>> instantiated;

decltype(ns::Box<int>::template Rebind<char>::count()) inDecltype;
void (*inFunction)(ns::Box<int>::template Rebind<char>::type);
Dependent<ns::Box<ns::Box<int>::template Rebind<char>::type>> inArgument;
