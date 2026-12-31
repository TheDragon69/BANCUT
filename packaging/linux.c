/* The executable doubles as a Python zipapp. Resolve it even when launched
   through a symlink or from a file manager with a different working directory. */
#include <limits.h>
#include <stdio.h>
#include <unistd.h>

int main(void) {
    char path[PATH_MAX];
    ssize_t n = readlink("/proc/self/exe", path, sizeof path);
    if (n <= 0 || (size_t)n >= sizeof path) {
        fputs("Cannot locate BANCUT executable\n", stderr);
        return 1;
    }
    path[n] = '\0';
    execl("/usr/bin/python3", "python3", "-I", path, (char *)NULL);
    perror("Cannot start /usr/bin/python3");
    return 1;
}
