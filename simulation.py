"""Time-stepped LTE downlink simulation: mobility, radio, traffic, handover and scheduling."""
import numpy as np

import channel
from enodeb import eNodeB
from ue import UE

FADING_SIGMA_DB = 4.0           # spread of the per-link fading
FADING_RHO = 0.98               # TTI-to-TTI correlation (coherence time of about 50 ms)
L3_FILTER = 0.02                # smoothing of the power measurements used for handover
BLER = 0.10                     # share of transport blocks that need a retransmission
HO_INTERRUPTION_S = 0.050       # no data while the UE switches cell
PING_PONG_WINDOW_S = 1.0        # returning to the previous cell this quickly is a ping-pong


class Simulation:
    def __init__(self, n_ues=12, cell_positions=(0.0, 1000.0, 2000.0), scheduler="pf",
                 load_mbps=1.5, hysteresis_db=3.0, time_to_trigger_s=0.160, seed=1,
                 packet_bits=12_000, speed_range=(5.0, 30.0)):
        # Two independent random streams, so that runs with the same seed see identical
        # mobility, fading and traffic whatever the scheduler or handover settings are.
        env_seed, harq_seed = np.random.SeedSequence(seed).spawn(2)
        self.rng = np.random.default_rng(env_seed)
        self.harq_rng = np.random.default_rng(harq_seed)

        self.hysteresis_db = hysteresis_db
        self.time_to_trigger_s = time_to_trigger_s
        self.arrival_rate = load_mbps * 1e6 / packet_bits            # packets per second per UE
        self.cells = [eNodeB(f"Tower {chr(65 + i)}", x, scheduler) for i, x in enumerate(cell_positions)]
        for j, cell in enumerate(self.cells):
            cell.index = j
        self.cell_x = np.array(cell_positions, dtype=float)
        self.x_min, self.x_max = min(cell_positions), max(cell_positions)
        self.ues = []
        for i in range(n_ues):
            speed = self.rng.uniform(*speed_range) * self.rng.choice((-1, 1))
            self.ues.append(UE(f"UE{i + 1}", self.rng.uniform(self.x_min, self.x_max), speed, packet_bits))
            self.ues[-1].index = i

    def _distances(self):
        pos = np.array([ue.position for ue in self.ues])
        return np.hypot(pos[:, None] - self.cell_x[None, :], channel.ANTENNA_HEIGHT_M)

    def _check_handover(self, ue, measured, now):
        """Event A3: a neighbour stays better than serving + hysteresis for the time-to-trigger."""
        serving = ue.serving.index
        neighbours = measured.copy()
        neighbours[serving] = -np.inf
        best = int(np.argmax(neighbours))
        if measured[best] <= measured[serving] + self.hysteresis_db:
            ue.ho_candidate = None
            return
        if ue.ho_candidate != best:
            ue.ho_candidate, ue.ho_candidate_since = best, now
        if now - ue.ho_candidate_since < self.time_to_trigger_s:
            return
        source, target = ue.serving, self.cells[best]
        target.attach(ue, source.detach(ue))                         # queued packets are forwarded
        ue.handovers += 1
        if target is ue.previous_cell and now - ue.last_handover_time < PING_PONG_WINDOW_S:
            ue.ping_pongs += 1
        ue.previous_cell, ue.last_handover_time = source, now
        ue.interrupted_until = now + HO_INTERRUPTION_S
        ue.ho_candidate = None

    def run(self, duration_s=30.0, sample_every_s=0.1):
        n_ue, n_cell = len(self.ues), len(self.cells)
        fading = np.zeros((n_ue, n_cell))
        measured = channel.rx_power_dbm(self._distances())
        for i, ue in enumerate(self.ues):                            # initial cell selection
            self.cells[int(np.argmax(measured[i]))].attach(ue)

        sample_every = max(1, round(sample_every_s / channel.TTI))
        timeline = {"t": [], "position": [], "serving": []}
        innovation = np.sqrt(1 - FADING_RHO ** 2) * FADING_SIGMA_DB

        for k in range(round(duration_s / channel.TTI)):
            now = k * channel.TTI

            # mobility and radio
            for ue in self.ues:
                ue.move(channel.TTI, self.x_min, self.x_max)
            fading = FADING_RHO * fading + innovation * self.rng.standard_normal((n_ue, n_cell))
            rx_dbm = channel.rx_power_dbm(self._distances()) + fading
            measured += L3_FILTER * (rx_dbm - measured)
            rx_mw = 10 ** (rx_dbm / 10)
            total_mw = rx_mw.sum(axis=1)

            # traffic: Poisson arrivals at the serving cell
            for ue, n_new in zip(self.ues, self.rng.poisson(self.arrival_rate * channel.TTI, n_ue)):
                for _ in range(n_new):
                    ue.serving.receive_packet(ue, ue.generate_packet(now))

            for i, ue in enumerate(self.ues):
                self._check_handover(ue, measured[i], now)

            # scheduling: every cell serves one of its UEs
            harq_ok = self.harq_rng.random(n_cell) >= BLER
            for j, cell in enumerate(self.cells):
                rates = {}
                for ue in cell.queues:
                    i = ue.index
                    sinr = rx_mw[i, j] / (total_mw[i] - rx_mw[i, j] + channel.NOISE_MW)
                    rates[ue] = channel.bits_per_tti(sinr) if now >= ue.interrupted_until else 0.0
                cell.serve(rates, now, harq_ok[j])

            if k % sample_every == 0:
                timeline["t"].append(now)
                timeline["position"].append([ue.position for ue in self.ues])
                timeline["serving"].append([ue.serving.index for ue in self.ues])

        return self._results(duration_s, timeline)

    def _results(self, duration_s, timeline):
        ues = self.ues
        throughput = np.array([ue.delivered_bits for ue in ues]) / duration_s / 1e6     # Mbit/s per UE
        latencies = np.concatenate([ue.latencies for ue in ues]) if any(ue.latencies for ue in ues) else np.array([])
        generated = sum(ue.packet_count for ue in ues)
        overflow = sum(ue.lost_overflow for ue in ues)
        expired = sum(ue.lost_expired for ue in ues)
        return dict(
            throughput_mbps=throughput,
            total_throughput_mbps=float(throughput.sum()),
            fairness=float(throughput.sum() ** 2 / (len(ues) * (throughput ** 2).sum())) if throughput.any() else 0.0,
            latencies_s=latencies,
            mean_latency_ms=float(latencies.mean() * 1e3) if len(latencies) else float("nan"),
            p95_latency_ms=float(np.percentile(latencies, 95) * 1e3) if len(latencies) else float("nan"),
            generated=generated,
            delivered=len(latencies),
            lost_overflow=overflow,
            lost_expired=expired,
            queued=sum(len(q) for c in self.cells for q in c.queues.values()),
            loss_pct=100 * (overflow + expired) / generated if generated else 0.0,
            handovers=sum(ue.handovers for ue in ues),
            ping_pongs=sum(ue.ping_pongs for ue in ues),
            timeline={k: np.array(v) for k, v in timeline.items()},
        )
