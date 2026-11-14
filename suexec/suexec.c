#include <unistd.h>
#include <stdio.h>
#include <stdlib.h>

int main(int argc, char *argv[]) {
    if (argc < 2) {
        char buf[1024];
        int len = snprintf(buf, sizeof(buf), "usage: %s <program> [args...]\n", argv[0]);
        write(2, buf, len);
        return 1;
    }

    // The setuid bit only gives us a root *effective* uid; the real uid is
    // still the caller's. Anything that checks getuid() (sudo, installers,
    // daemons, ...) would therefore still think it is not root, so promote
    // the real uid/gid as well.
    // Order matters: once setuid(0) drops the "we may switch identity" power
    // it can no longer be undone, so do gid/groups first.
    if (geteuid() == 0 && getuid() != 0) {
        setgid(0);                      // real gid -> wheel
        setgroups(0, NULL);             // drop inherited supplementary groups
        setuid(0);                      // real + effective + saved uid -> root
    }

    // execvp() needs PATH; fall back to the default one if it's missing
    if (getenv("PATH") == NULL) {
        char path[1024];
        if (confstr(_CS_PATH, path, sizeof(path)) > 0)
            setenv("PATH", path, 0);
    }

    // execvp() searches PATH, so a bare name like "ls" works too, while
    // execv() would have looked for a "./ls" relative to the cwd.
    execvp(argv[1], &argv[1]);

    // Only reached if exec fails
    perror("execvp");
    return 1;
}

