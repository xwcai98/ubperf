// Compile against the installed DCMI header so Python never assumes a vendor
// struct layout.
#include <dcmi_interface_api.h>
#include <stdint.h>

int ubperf_read_v1(int device, int unit, int port, uint64_t *out, int count) {
  struct dcmi_ub_port_info id = {.udie_id = unit, .port_id = port};
  struct dcmi_port_pkt_stats_info s = {0};
  int status = dcmiv2_get_port_pkt_stats_info(device, &id, &s);
  if (status != 0) {
    return status;
  }
  const uint64_t counters[] = {
      s.tx_busi_flit_num,    s.rx_busi_flit_num,    s.ub_mem_pkt_cnt_tx,
      s.ub_mem_pkt_cnt_rx,   s.ub_umoc_ctph_cnt_tx, s.ub_umoc_ctph_cnt_rx,
      s.ub_umoc_ntph_cnt_tx, s.ub_umoc_ntph_cnt_rx, s.retry_req_sum,
      s.retry_ack_sum,       s.crc_error_sum};
  if (count != (int)(sizeof(counters) / sizeof(counters[0]))) {
    return -1;
  }
  for (int i = 0; i < count; ++i) {
    out[i] = counters[i];
  }
  return 0;
}
