int ms_inline_asm(int value) {
    __asm {
        mov eax, value
        add eax, 2
        mov value, eax
    }
    return value;
}
