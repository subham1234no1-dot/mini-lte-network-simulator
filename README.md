# Mini LTE Network Simulator

A software-only LTE downlink simulator in Python. Users (UEs) drive along a road covered by three base stations (eNodeBs). The simulator models the radio channel, traffic queues, packet scheduling, latency, packet loss and handover, and measures how scheduler choice and handover settings change network performance.

It runs in simulated time with a 1 ms step (one LTE subframe), so 30 seconds of network time take a few seconds to compute. Runs are seeded and reproduce exactly.

```
UE traffic (Poisson) ─► per-UE queue at the serving eNodeB ─► scheduler picks one UE per TTI
                                                                      │
UE position ─► path loss + fading ─► SINR ─► bits per TTI ────────────┘
                     │
                     └─► filtered power measurements ─► handover decision (hysteresis + time-to-trigger)
```

## What is modelled

| Part | Model |
|---|---|
| Layout | 3 eNodeBs 1 km apart on a 2 km road, 10 MHz carrier (50 resource blocks) |
| Mobility | Each UE moves at a constant 5–30 m/s and turns around at the ends of the road |
| Path loss | 3GPP macro-cell model, L = 128.1 + 37.6 log10(d/km), 46 dBm transmit power |
| Fading | Time-correlated fading per UE–cell link, 4 dB spread |
| Interference | SINR counts the other two eNodeBs as interferers, plus thermal noise (9 dB noise figure) |
| Data rate | Attenuated Shannon bound, 0.6·log2(1 + SINR), capped at 4.4 bit/s/Hz |
| Traffic | Poisson arrivals of 1500-byte packets for every UE |
| Scheduling | One UE per cell per TTI: round robin, proportional fair or max rate |
| Retransmission | 10 % of transport blocks fail and are sent again in a later TTI |
| Packet loss | Buffer overflow (100 packets per UE) and a 300 ms discard timer |
| Handover | A neighbour must beat the serving cell by a hysteresis margin for a time-to-trigger. Queued packets are forwarded to the new cell. Data pauses for 50 ms |

## Results

Default scenario: 12 UEs, 30 s simulated, seed 1.

### Scheduler comparison

With every queue kept full, the schedulers show the classic trade-off between total throughput and fairness:

| Scheduler | Total throughput | Best UE | Worst UE | Jain fairness |
|---|---|---|---|---|
| Round robin | 78.1 Mbit/s | 20.8 Mbit/s | 2.04 Mbit/s | 0.674 |
| Proportional fair | 84.9 Mbit/s | 21.5 Mbit/s | 2.60 Mbit/s | 0.707 |
| Max rate | 106.7 Mbit/s | 34.0 Mbit/s | 0.07 Mbit/s | 0.392 |

Max rate carries the most data but starves the user with the worst channel. Proportional fair beats round robin on both total throughput and the worst user, because it serves each UE when its own channel is good.

At a load of 2 Mbit/s per UE, which is enough to congest the cells some of the time:

| Scheduler | Mean latency | 95th percentile latency | Packet loss |
|---|---|---|---|
| Round robin | 29.0 ms | 240 ms | 4.17 % |
| Proportional fair | 30.2 ms | 233 ms | 3.03 % |
| Max rate | 20.8 ms | 151 ms | 2.66 % |

Here all three deliver nearly the same throughput, since most of the offered traffic gets through. Round robin loses the most packets because it gives every UE equal turns regardless of channel quality.

![Scheduler comparison](results/1_scheduler_comparison.png)

### Handover parameters

| Hysteresis | Time-to-trigger | Handovers | Ping-pongs | Packet loss |
|---|---|---|---|---|
| 0 dB | 0 ms | 345 | 314 | 1.54 % |
| 3 dB | 0 ms | 107 | 79 | 1.91 % |
| 3 dB | 160 ms | 13 | 4 | 3.03 % |
| 6 dB | 320 ms | 5 | 0 | 6.45 % |

A ping-pong is a handover back to the previous cell within 1 second. With no hysteresis the UEs bounce between cells on every fading swing. Adding 3 dB and 160 ms cuts handovers by 96 %. Going further removes ping-pongs completely but keeps UEs on a weakening cell for longer, and packet loss doubles.

The loss column favours the aggressive settings more than a real network would. This simulator charges each handover only a 50 ms data pause. It does not model signalling load or failed handovers, which are the real cost of ping-pongs.

![UE tracks and serving cell](results/2_handover_tracks.png)
![Handover parameters](results/3_handover_parameters.png)

## Run

Developed and tested with Python 3.13.

```
pip install -r requirements.txt
python main.py
```

Results are printed and written to `results/` (three plots and `summary.txt`). Options:

```
python main.py --ues 20 --load 1.0 --duration 60 --seed 5
```

| Option | Default | Meaning |
|---|---|---|
| `--ues` | 12 | Number of users |
| `--load` | 2.0 | Offered downlink traffic per user, Mbit/s |
| `--duration` | 30 | Simulated seconds per run |
| `--seed` | 1 | Random seed |

To use the simulator from your own code:

```python
from simulation import Simulation

result = Simulation(n_ues=8, scheduler="pf", hysteresis_db=3.0, time_to_trigger_s=0.160).run(20.0)
print(result["total_throughput_mbps"], result["p95_latency_ms"], result["handovers"])
```

## Tests

```
pip install pytest
python -m pytest tests
```

The tests check the radio model against hand-calculated values, each scheduler's behaviour, buffer overflow, the discard timer, retransmission, handover between cells, and that every generated packet ends up delivered, lost or still queued.

## Files

| File | Contents |
|---|---|
| `channel.py` | Path loss, noise and the SINR-to-rate mapping |
| `packet.py` | `Packet` |
| `ue.py` | `UE`: mobility, traffic and per-user statistics |
| `enodeb.py` | `eNodeB`: queues, the three schedulers, discard timer |
| `simulation.py` | `Simulation`: the time-stepped loop, fading, handover and result metrics |
| `main.py` | The two experiments and the plots |

## Limitations

- Downlink only, on a one-dimensional road with three cells.
- The scheduler gives the whole carrier to one UE per TTI. Real LTE splits resource blocks between several UEs.
- Retransmissions use a fixed 10 % block error rate, not one derived from SINR and modulation.
- Handover has no signalling cost or failure model.
- No core network, control-plane procedures or uplink.
