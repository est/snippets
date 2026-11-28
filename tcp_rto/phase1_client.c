/* Phase 1: prove that a deliberately low TTL makes the SYN die in the
 * middle, that TCP retransmits the SYN (same seq), and that raising the TTL
 * lets a later retransmission complete the handshake.
 *
 * Usage: phase1_client <server-ip> <port> <raise-ttl-at-seconds>
 */
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>

static double now(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (double)ts.tv_sec + (double)ts.tv_nsec / 1e9;
}

static int set_ttl(int fd, int ttl) {
    return setsockopt(fd, IPPROTO_IP, IP_TTL, &ttl, sizeof ttl);
}

int main(int argc, char **argv) {
    const char *ip = argc > 1 ? argv[1] : "10.0.2.2";
    int port = argc > 2 ? atoi(argv[2]) : 9000;
    double raise_at = argc > 3 ? atof(argv[3]) : 2.5;

    int fd = socket(AF_INET, SOCK_STREAM, 0);
    if (fd < 0) { perror("socket"); return 1; }
    int flags = fcntl(fd, F_GETFL, 0);
    fcntl(fd, F_SETFL, flags | O_NONBLOCK);

    set_ttl(fd, 1); /* the poisoned TTL */

    struct sockaddr_in a;
    memset(&a, 0, sizeof a);
    a.sin_family = AF_INET;
    a.sin_port = htons((unsigned short)port);
    inet_pton(AF_INET, ip, &a.sin_addr);

    double t0 = now();
    int r = connect(fd, (void *)&a, sizeof a);
    fprintf(stderr, "[client] connect() -> %d (%s)\n", r, r ? strerror(errno) : "immediate ok");

    int raised = 0;
    unsigned int last_state = 0xFF;
    unsigned int last_retrans = 0xFF;
    double last_print = -1.0;
    for (;;) {
        double t = now() - t0;
        if (!raised && t >= raise_at) {
            set_ttl(fd, 64);
            raised = 1;
            fprintf(stderr, "[client] t=%.2fs: raised IP_TTL to 64\n", t);
        }

        struct tcp_info ti;
        socklen_t len = sizeof ti;
        memset(&ti, 0, sizeof ti);
        if (getsockopt(fd, IPPROTO_TCP, TCP_INFO, &ti, &len) == 0) {
            if (ti.tcpi_state != last_state || ti.tcpi_total_retrans != last_retrans ||
                t - last_print >= 1.0) {
                fprintf(stderr, "[client] t=%.2fs state=%u total_retrans=%u\n",
                        t, ti.tcpi_state, ti.tcpi_total_retrans);
                last_state = ti.tcpi_state;
                last_retrans = ti.tcpi_total_retrans;
                last_print = t;
            }
            if (ti.tcpi_state == TCP_ESTABLISHED) {
                fprintf(stderr, "[client] ESTABLISHED at t=%.2fs (total_retrans=%u)\n",
                        now() - t0, ti.tcpi_total_retrans);
                break;
            }
            if (ti.tcpi_state == TCP_CLOSE) {
                int err = 0;
                socklen_t el = sizeof err;
                getsockopt(fd, SOL_SOCKET, SO_ERROR, &err, &el);
                fprintf(stderr, "[client] socket closed early at t=%.2fs (SO_ERROR=%d %s)\n",
                        t, err, strerror(err));
                return 1;
            }
        }
        if (t > 25.0) {
            fprintf(stderr, "[client] giving up after %.1fs\n", t);
            return 1;
        }
        usleep(100 * 1000);
    }
    close(fd);
    return 0;
}
