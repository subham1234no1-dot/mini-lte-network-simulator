import numpy as np
import pytest

import channel
from enodeb import eNodeB
from simulation import Simulation
from ue import UE


# ---------------------------------------------------------------- radio model
def test_path_loss_reference_and_slope():
    assert channel.path_loss_db(1000.0) == pytest.approx(128.1)
    assert channel.path_loss_db(10_000.0) - channel.path_loss_db(1000.0) == pytest.approx(37.6)
    assert channel.path_loss_db(1.0) == channel.path_loss_db(channel.MIN_DISTANCE_M)


def test_noise_floor():
    assert channel.NOISE_DBM == pytest.approx(-95.5, abs=0.1)      # 9 MHz, 9 dB noise figure


def test_spectral_efficiency_limits():
    assert channel.spectral_efficiency(10 ** (-11 / 10)) == 0.0
    assert channel.spectral_efficiency(1.0) == pytest.approx(0.6)  # 0 dB: 0.6 * log2(2)
    assert channel.spectral_efficiency(1e6) == channel.SE_MAX
    assert channel.bits_per_tti(1e6) == pytest.approx(39_600)      # 4.4 bit/s/Hz * 9 MHz * 1 ms


# ---------------------------------------------------------------- UE
def test_ue_turns_around_at_the_end_of_the_road():
    ue = UE("UE1", 95.0, speed=10.0)
    ue.move(1.0, 0.0, 100.0)
    assert ue.position == pytest.approx(95.0) and ue.speed == -10.0


def test_packets_are_numbered_and_timestamped():
    ue = UE("UE1", 0.0)
    first, second = ue.generate_packet(0.5), ue.generate_packet(0.7)
    assert (first.packet_id, second.packet_id) == (1, 2)
    assert second.created_time == 0.7 and str(second) == "Packet-2 from UE1"


# ---------------------------------------------------------------- eNodeB
def cell_with(n_ues, **kw):
    cell = eNodeB("Tower A", 0.0, **kw)
    ues = [UE(f"UE{i + 1}", 100.0 * (i + 1)) for i in range(n_ues)]
    for ue in ues:
        cell.attach(ue)
    return cell, ues


def test_signal_strength_falls_with_distance():
    cell, (near, far) = cell_with(2)
    assert cell.signal_strength(near) > cell.signal_strength(far)


def test_full_buffer_drops_packets():
    cell, (ue,) = cell_with(1, buffer_packets=3)
    accepted = [cell.receive_packet(ue, ue.generate_packet()) for _ in range(5)]
    assert accepted == [True, True, True, False, False]
    assert ue.lost_overflow == 2


def test_packet_spans_several_ttis_and_latency_is_recorded():
    cell, (ue,) = cell_with(1)
    cell.receive_packet(ue, ue.generate_packet(0.0))               # 12 000 bits
    assert cell.transmit(ue, 5_000, 0.000) == 0
    assert cell.transmit(ue, 5_000, 0.001) == 0
    assert cell.transmit(ue, 5_000, 0.002) == 1
    assert ue.delivered_bits == 12_000
    assert ue.latencies == [pytest.approx(0.003)]


def test_discard_timer_drops_stale_packets():
    cell, (ue,) = cell_with(1, delay_budget_s=0.3)
    cell.receive_packet(ue, ue.generate_packet(0.0))
    cell.receive_packet(ue, ue.generate_packet(0.2))
    cell.serve({ue: 0.0}, now=0.4)
    assert ue.lost_expired == 1 and len(cell.queues[ue]) == 1


def test_failed_transport_block_keeps_data_queued():
    cell, (ue,) = cell_with(1)
    cell.receive_packet(ue, ue.generate_packet(0.0))
    cell.serve({ue: 20_000.0}, now=0.0, harq_ok=False)
    assert ue.delivered_bits == 0 and len(cell.queues[ue]) == 1
    cell.serve({ue: 20_000.0}, now=0.001)
    assert ue.delivered_bits == 12_000


def loaded_cell(scheduler):
    cell, ues = cell_with(3, scheduler=scheduler)
    for ue in ues:
        for _ in range(50):
            cell.receive_packet(ue, ue.generate_packet(0.0))
    return cell, ues


def test_round_robin_gives_equal_turns():
    cell, ues = loaded_cell("rr")
    rates = dict(zip(ues, (30_000.0, 20_000.0, 10_000.0)))
    served = [cell.serve(rates, 0.001 * k) for k in range(6)]
    assert served == ues + ues


def test_round_robin_skips_users_without_data():
    cell, ues = loaded_cell("rr")
    cell.queues[ues[1]].clear()
    served = [cell.serve(dict.fromkeys(ues, 10_000.0), 0.001 * k) for k in range(4)]
    assert served == [ues[0], ues[2], ues[0], ues[2]]


def test_max_rate_always_serves_the_best_channel():
    cell, ues = loaded_cell("maxrate")
    rates = dict(zip(ues, (10_000.0, 30_000.0, 20_000.0)))
    assert {cell.serve(rates, 0.001 * k) for k in range(10)} == {ues[1]}


def test_proportional_fair_shares_time_between_unequal_channels():
    cell, ues = loaded_cell("pf")
    rates = dict(zip(ues, (30_000.0, 20_000.0, 10_000.0)))
    turns = dict.fromkeys(ues, 0)
    for k in range(300):
        for ue in ues:                                             # keep every queue backlogged
            cell.receive_packet(ue, ue.generate_packet(0.001 * k))
        turns[cell.serve(rates, 0.001 * k)] += 1
    assert all(80 <= n <= 120 for n in turns.values())             # constant channels -> equal airtime


def test_unknown_scheduler_is_rejected():
    with pytest.raises(ValueError):
        eNodeB("Tower A", 0.0, scheduler="fifo")


# ---------------------------------------------------------------- whole simulation
def one_ue_crossing(**kw):
    sim = Simulation(n_ues=1, cell_positions=(0.0, 1000.0), load_mbps=0.5, seed=3, **kw)
    ue = sim.ues[0]
    ue.position, ue.speed = 300.0, 100.0                           # drives from Tower A to Tower B
    return sim, ue, sim.run(4.0)


def test_handover_to_the_next_cell():
    sim, ue, res = one_ue_crossing()
    assert res["timeline"]["serving"][0, 0] == 0
    assert ue.serving is sim.cells[1]
    assert res["handovers"] >= 1


def test_hysteresis_and_time_to_trigger_remove_ping_pongs():
    _, _, eager = one_ue_crossing(hysteresis_db=0.0, time_to_trigger_s=0.0)
    _, _, damped = one_ue_crossing(hysteresis_db=3.0, time_to_trigger_s=0.160)
    assert eager["ping_pongs"] > 0
    assert damped["ping_pongs"] == 0
    assert damped["handovers"] < eager["handovers"]


def test_every_packet_is_accounted_for():
    res = Simulation(n_ues=6, load_mbps=3.0, seed=2).run(3.0)
    assert res["generated"] == res["delivered"] + res["lost_overflow"] + res["lost_expired"] + res["queued"]
    assert res["loss_pct"] > 0                                     # this load is above capacity


def test_same_seed_gives_identical_results():
    a = Simulation(n_ues=4, seed=11).run(2.0)
    b = Simulation(n_ues=4, seed=11).run(2.0)
    assert np.array_equal(a["throughput_mbps"], b["throughput_mbps"])
    assert np.array_equal(a["latencies_s"], b["latencies_s"])


def test_light_load_is_delivered_with_low_latency():
    res = Simulation(n_ues=6, load_mbps=0.2, seed=4).run(5.0)
    assert res["loss_pct"] < 0.5
    assert res["mean_latency_ms"] < 10
    assert res["total_throughput_mbps"] == pytest.approx(6 * 0.2, rel=0.1)
