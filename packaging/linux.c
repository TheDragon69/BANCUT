/* Resolve the application directory even through /usr/bin/bancut. */
#include <limits.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

int main(void) {
    char path[PATH_MAX];
    ssize_t n = readlink("/proc/self/exe", path, sizeof path);
    if (n <= 0 || (size_t)n >= sizeof path) {
        fputs("Cannot locate BANCUT executable\n", stderr);
        return 1;
    }
    path[n] = '\0';
    char *slash = strrchr(path, '/');
    if (!slash) return 1;
    *slash = '\0';
    if (chdir(path) != 0) {
        perror("Cannot open BANCUT directory");
        return 1;
    }
    execl("/usr/bin/python3", "python3", "-I", "scripts/linux_window.py", (char *)NULL);
    perror("Cannot start /usr/bin/python3");
    return 1;
}
