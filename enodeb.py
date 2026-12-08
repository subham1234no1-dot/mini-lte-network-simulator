from collections import deque

import channel

SCHEDULERS = ("rr", "pf", "maxrate")


class eNodeB:
    """A cell with one downlink queue per attached UE and a per-TTI scheduler.

    Schedulers (one UE gets the whole carrier in each TTI):
      rr       round robin: equal turns, ignores the channel
      pf       proportional fair: highest instantaneous rate relative to the UE's own average
      maxrate  always the UE with the best channel: highest cell throughput, unfair
    """

    def __init__(self, name, position, scheduler="pf", buffer_packets=100,
                 delay_budget_s=0.300, pf_window_tti=100):
        if scheduler not in SCHEDULERS:
            raise ValueError(f"scheduler must be one of {SCHEDULERS}")
        self.name = name
        self.position = position
        self.scheduler = scheduler
        self.buffer_packets = buffer_packets
        self.delay_budget_s = delay_budget_s       # packets older than this are discarded
        self.pf_window_tti = pf_window_tti
        self.queues = {}                           # UE -> deque of Packet
        self._last_served = None

    # ------------------------------------------------------------ attachment
    def attach(self, ue, queue=None):
        """Connect a UE. A queue forwarded from the previous cell keeps its packets."""
        self.queues[ue] = queue if queue is not None else deque()
        ue.serving = self

    def detach(self, ue):
        return self.queues.pop(ue)

    def signal_strength(self, ue):
        """Mean received power [dBm] from this cell at the UE (path loss only)."""
        d = (abs(self.position - ue.position) ** 2 + channel.ANTENNA_HEIGHT_M ** 2) ** 0.5
        return float(channel.rx_power_dbm(d))

    # ------------------------------------------------------------ data path
    def receive_packet(self, ue, packet):
        """Queue a packet for the UE. Returns False if the buffer is full (packet dropped)."""
        q = self.queues[ue]
        if len(q) >= self.buffer_packets:
            ue.lost_overflow += 1
            return False
        q.append(packet)
        return True

    def _discard_expired(self, now):
        for ue, q in self.queues.items():
            while q and now - q[0].created_time > self.delay_budget_s:
                q.popleft()
                ue.lost_expired += 1

    def select_ue(self, rates):
        """Pick the UE to serve this TTI. rates maps UE -> bits it could receive now."""
        ready = [ue for ue, q in self.queues.items() if q and rates.get(ue, 0) > 0]
        if not ready:
            return None
        if self.scheduler == "maxrate":
            return max(ready, key=lambda ue: rates[ue])
        if self.scheduler == "pf":
            return max(ready, key=lambda ue: rates[ue] / ue.avg_rate)
        order = list(self.queues)                  # round robin: next ready UE after the last one
        start = order.index(self._last_served) + 1 if self._last_served in self.queues else 0
        for ue in order[start:] + order[:start]:
            if ue in ready:
                return ue

    def transmit(self, ue, bits, now):
        """Send up to `bits` from the UE's queue. Returns the number of packets completed."""
        q, done = self.queues[ue], 0
        while bits > 0 and q:
            pkt = q[0]
            sent = min(pkt.remaining_bits, bits)
            pkt.remaining_bits -= sent
            bits -= sent
            ue.delivered_bits += sent
            if pkt.remaining_bits == 0:
                q.popleft()
                ue.latencies.append(now + channel.TTI - pkt.created_time)
                done += 1
        return done

    def serve(self, rates, now, harq_ok=True):
        """Run one TTI: discard stale packets, schedule one UE and transmit to it.

        harq_ok=False models a failed transport block: the TTI is used up and the
        data stays queued for retransmission."""
        self._discard_expired(now)
        ue = self.select_ue(rates)
        served_bits = 0
        if ue is not None:
            self._last_served = ue
            if harq_ok:
                before = ue.delivered_bits
                self.transmit(ue, int(rates[ue]), now)
                served_bits = ue.delivered_bits - before
        a = 1 / self.pf_window_tti
        for other in self.queues:
            other.avg_rate = max((1 - a) * other.avg_rate + a * (served_bits if other is ue else 0), 1.0)
        return ue
