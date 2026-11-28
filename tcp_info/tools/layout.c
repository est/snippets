#include <stdio.h>
#include <stddef.h>
#include <stdint.h>
#include <sys/types.h>
#include <netinet/in.h>
#include <sys/socket.h>
/* 从 apple-oss-distributions/xnu 的 bsd/netinet/tcp_private.h 取来，见同目录 */
#include "xnu_tcp_private.h"
#define P(f) printf("%-34s %zu %zu\n", #f, offsetof(struct tcp_info, f), sizeof(((struct tcp_info*)0)->f))
int main(void){
  printf("sizeof(tcp_info)=%zu\n", sizeof(struct tcp_info));
  P(tcpi_state);P(tcpi_options);P(tcpi_snd_wscale);P(tcpi_rcv_wscale);
  P(tcpi_flags);P(tcpi_rto);P(tcpi_snd_mss);P(tcpi_rcv_mss);
  P(tcpi_rttcur);P(tcpi_srtt);P(tcpi_rttvar);P(tcpi_rttbest);
  P(tcpi_snd_ssthresh);P(tcpi_snd_cwnd);P(tcpi_rcv_space);P(tcpi_snd_wnd);
  P(tcpi_snd_nxt);P(tcpi_rcv_nxt);P(tcpi_last_outif);P(tcpi_snd_sbbytes);
  P(tcpi_txpackets);P(tcpi_txbytes);P(tcpi_txretransmitbytes);P(tcpi_txunacked);
  P(tcpi_rxpackets);P(tcpi_rxbytes);P(tcpi_rxduplicatebytes);P(tcpi_rxoutoforderbytes);
  P(tcpi_snd_bw);P(tcpi_synrexmits);
  P(tcpi_cell_rxpackets);P(tcpi_cell_rxbytes);P(tcpi_cell_txpackets);P(tcpi_cell_txbytes);
  P(tcpi_wifi_rxpackets);P(tcpi_wifi_rxbytes);P(tcpi_wifi_txpackets);P(tcpi_wifi_txbytes);
  P(tcpi_wired_rxpackets);P(tcpi_wired_rxbytes);P(tcpi_wired_txpackets);P(tcpi_wired_txbytes);
  P(tcpi_connstatus);P(tcpi_ecn_recv_ce);P(tcpi_ecn_recv_cwr);P(tcpi_rcvoopack);P(tcpi_pawsdrop);
  P(tcpi_sack_recovery_episode);P(tcpi_reordered_pkts);P(tcpi_dsack_sent);
  P(tcpi_dsack_recvd);P(tcpi_flowhash);P(tcpi_txretransmitpackets);
  P(tcpi_rcv_srtt);P(tcpi_client_accecn_state);P(tcpi_server_accecn_state);
  P(tcpi_ecn_capable_packets_sent);P(tcpi_ecn_capable_packets_acked);
  P(tcpi_ecn_capable_packets_marked);P(tcpi_ecn_capable_packets_lost);
  P(tcpi_received_ce_packets);P(tcpi_received_ect0_bytes);P(tcpi_received_ect1_bytes);
  P(tcpi_received_ce_bytes);
  P(tcpi_delivered_ect0_bytes);P(tcpi_delivered_ect1_bytes);P(tcpi_delivered_ce_bytes);
  P(tcpi_flow_control_total_time);P(tcpi_rcvwnd_limited_total_time);
  P(tcpi_pacing_rate);P(tcpi_max_pacing_rate);
  return 0;
}
