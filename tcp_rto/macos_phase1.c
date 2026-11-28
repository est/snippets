/* Native macOS phase 1: send a SYN with TTL=1 toward an external host.
 * The first router on the path drops it, so the kernel retransmits the SYN.
 * After <raise-at> seconds we bump IP_TTL to 64; the next retransmission
 * completes the handshake.
 *
 * No root required: the retransmit count comes from TCP_CONNECTION_INFO.
 *
 * Usage: macos_phase1 <host> <port> <raise-at-seconds>
 */
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <netinet/tcp_fsm.h>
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
    const char *host = argc > 1 ? argv[1] : "1.1.1.1";
    int port = argc > 2 ? atoi(argv[2]) : 80;
    double raise_at = argc > 3 ? atof(argv[3]) : 2.5;

    int fd = socket(AF_INET, SOCK_STREAM, 0);
    if (fd < 0) { perror("socket"); return 1; }
    int flags = fcntl(fd, F_GETFL, 0);
    fcntl(fd, F_SETFL, flags | O_NONBLOCK);

    set_ttl(fd, 1);

    struct sockaddr_in a;
    memset(&a, 0, sizeof a);
    a.sin_family = AF_INET;
    a.sin_port = htons((unsigned short)port);
    if (inet_pton(AF_INET, host, &a.sin_addr) != 1) {
        fprintf(stderr, "bad address: %s\n", host);
        return 1;
    }

    double t0 = now();
    int r = connect(fd, (void *)&a, sizeof a);
    fprintf(stderr, "[mac] connect(%s:%d) -> %d (%s), TTL=1\n",
            host, port, r, r ? strerror(errno) : "ok");

    int raised = 0;
    unsigned long last_retrans = 0;
    unsigned int last_state = 0xFF;
    double last_print = -1.0;
    for (;;) {
        double t = now() - t0;
        if (!raised && t >= raise_at) {
            set_ttl(fd, 64);
            raised = 1;
            fprintf(stderr, "[mac] t=%.2fs: raised IP_TTL to 64\n", t);
        }

        struct tcp_connection_info ci;
        socklen_t l = sizeof ci;
        memset(&ci, 0, sizeof ci);
        if (getsockopt(fd, IPPROTO_TCP, TCP_CONNECTION_INFO, &ci, &l) == 0) {
            if (ci.tcpi_state != last_state) {
                fprintf(stderr, "[mac] t=%.2fs state -> %u\n", t, ci.tcpi_state);
                last_state = ci.tcpi_state;
            }
            if (ci.tcpi_state == TCPS_CLOSED) {
                int err = 0;
                socklen_t el = sizeof err;
                getsockopt(fd, SOL_SOCKET, SO_ERROR, &err, &el);
                fprintf(stderr, "[mac] socket closed early at t=%.2fs (SO_ERROR=%d %s)\n",
                        t, err, strerror(err));
                return 1;
            }
            if (ci.tcpi_txretransmitpackets != last_retrans || t - last_print >= 0.3) {
                fprintf(stderr, "[mac] t=%.2fs state=%u txpkts=%llu retrans_pkts=%llu retrans_bytes=%llu\n",
                        t, ci.tcpi_state,
                        (unsigned long long)ci.tcpi_txpackets,
                        (unsigned long long)ci.tcpi_txretransmitpackets,
                        (unsigned long long)ci.tcpi_txretransmitbytes);
                last_retrans = ci.tcpi_txretransmitpackets;
                last_print = t;
            }
            /* The handshake is done once we reach ESTABLISHED or beyond.  The
             * server may close immediately, so we might only ever observe
             * CLOSE_WAIT/FIN_WAIT rather than the transient ESTABLISHED. */
            if (ci.tcpi_state >= TCPS_ESTABLISHED) {
                fprintf(stderr, "[mac] handshake complete at t=%.2fs (state=%u)\n",
                        now() - t0, ci.tcpi_state);
                break;
            }
        }
        if (t > 25.0) {
            fprintf(stderr, "[mac] giving up after %.1fs\n", t);
            return 1;
        }
        usleep(100 * 1000);
    }
    close(fd);
    return 0;
}
