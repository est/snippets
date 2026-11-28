/* Minimal TCP server: accept one connection, read exactly N bytes, report
 * how many bytes were 'A', 'B' or something else.  Used to prove what the
 * endpoint actually received (as opposed to what the middle saw). */
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <netinet/in.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <unistd.h>

int main(int argc, char **argv) {
    int port = argc > 1 ? atoi(argv[1]) : 9000;
    int want = argc > 2 ? atoi(argv[2]) : 8192;

    int fd = socket(AF_INET, SOCK_STREAM, 0);
    if (fd < 0) { perror("socket"); return 1; }
    int one = 1;
    setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one);

    struct sockaddr_in a;
    memset(&a, 0, sizeof a);
    a.sin_family = AF_INET;
    a.sin_addr.s_addr = INADDR_ANY;
    a.sin_port = htons((unsigned short)port);
    if (bind(fd, (void *)&a, sizeof a) < 0) { perror("bind"); return 1; }
    if (listen(fd, 1) < 0) { perror("listen"); return 1; }
    fprintf(stderr, "[server] listening on %d, expecting %d bytes\n", port, want);

    int c = accept(fd, NULL, NULL);
    if (c < 0) { perror("accept"); return 1; }
    fprintf(stderr, "[server] accepted\n");

    char *buf = calloc(1, (size_t)want + 1);
    int got = 0;
    while (got < want) {
        ssize_t n = read(c, buf + got, (size_t)(want - got));
        if (n <= 0) break;
        got += (int)n;
    }

    int na = 0, nb = 0, other = 0;
    for (int i = 0; i < got; i++) {
        if (buf[i] == 'A') na++;
        else if (buf[i] == 'B') nb++;
        else other++;
    }
    fprintf(stderr, "[server] received %d bytes: A=%d B=%d other=%d\n", got, na, nb, other);
    printf("%.*s\n", got, buf);
    fflush(stdout);

    close(c);
    close(fd);
    return 0;
}
