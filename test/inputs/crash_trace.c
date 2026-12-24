int before_crash(void) { return 1; }

// Makes Clang's parser crash on purpose
#pragma clang __debug parser_crash
