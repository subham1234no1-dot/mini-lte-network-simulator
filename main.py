"""Mini LTE network simulator.

Runs two experiments on the same road, users, fading and traffic:
  1. scheduler comparison      (round robin / proportional fair / max rate)
  2. handover parameter study  (hysteresis and time-to-trigger)
Prints the results and writes plots and summary.txt to ./results
"""
import argparse
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from simulation import Simulation

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
SCHEDULER_NAMES = {"rr": "Round robin", "pf": "Proportional fair", "maxrate": "Max rate"}
FULL_BUFFER_MBPS = 50.0
HANDOVER_SETTINGS = ((0.0, 0.0), (3.0, 0.0), (3.0, 0.160), (6.0, 0.320))     # (hysteresis dB, TTT s)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--duration", type=float, default=30.0, help="simulated time per run [s]")
    ap.add_argument("--ues", type=int, default=12, help="number of users")
    ap.add_argument("--load", type=float, default=2.0, help="offered downlink load per user [Mbit/s]")
    ap.add_argument("--seed", type=int, default=1)
    args = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    common = dict(n_ues=args.ues, load_mbps=args.load, seed=args.seed)

    lines = []
    log = lambda s="": (print(s, flush=True), lines.append(s))
    log(f"Scenario: 3 eNodeBs 1 km apart, {args.ues} UEs at 5-30 m/s, {args.load} Mbit/s offered per UE "
        f"({args.ues * args.load:.1f} Mbit/s total), {args.duration:.0f} s simulated, seed {args.seed}")

    # ---------------- 1. schedulers
    log("\n=== 1a. SCHEDULER COMPARISON, LOADED NETWORK (hysteresis 3 dB, time-to-trigger 160 ms) ===")
    log(f"{'scheduler':20s}{'thr[Mbit/s]':>12s}{'worst UE':>10s}{'fairness':>10s}"
        f"{'lat mean[ms]':>14s}{'lat p95[ms]':>13s}{'loss[%]':>9s}")
    sched = {}
    for key, name in SCHEDULER_NAMES.items():
        r = sched[key] = Simulation(scheduler=key, **common).run(args.duration)
        log(f"{name:20s}{r['total_throughput_mbps']:12.2f}{r['throughput_mbps'].min():10.2f}{r['fairness']:10.3f}"
            f"{r['mean_latency_ms']:14.1f}{r['p95_latency_ms']:13.1f}{r['loss_pct']:9.2f}")

    # full buffer: more traffic than the best channel can carry, so no queue ever empties
    log(f"\n=== 1b. SCHEDULER COMPARISON, FULL BUFFER ({FULL_BUFFER_MBPS:.0f} Mbit/s offered per UE) ===")
    log(f"{'scheduler':20s}{'thr[Mbit/s]':>12s}{'best UE':>10s}{'worst UE':>10s}{'fairness':>10s}")
    full = {}
    for key, name in SCHEDULER_NAMES.items():
        r = full[key] = Simulation(scheduler=key, **{**common, "load_mbps": FULL_BUFFER_MBPS}).run(args.duration)
        log(f"{name:20s}{r['total_throughput_mbps']:12.2f}{r['throughput_mbps'].max():10.2f}"
            f"{r['throughput_mbps'].min():10.2f}{r['fairness']:10.3f}")

    # ---------------- 2. handover parameters
    log("\n=== 2. HANDOVER PARAMETERS (proportional fair scheduler) ===")
    log(f"{'hysteresis':>10s}{'TTT[ms]':>9s}{'handovers':>11s}{'ping-pongs':>12s}{'loss[%]':>9s}{'lat p95[ms]':>13s}")
    ho = {}
    for hyst, ttt in HANDOVER_SETTINGS:
        r = ho[(hyst, ttt)] = Simulation(scheduler="pf", hysteresis_db=hyst, time_to_trigger_s=ttt,
                                         **common).run(args.duration)
        log(f"{hyst:8.0f} dB{ttt * 1e3:9.0f}{r['handovers']:11d}{r['ping_pongs']:12d}"
            f"{r['loss_pct']:9.2f}{r['p95_latency_ms']:13.1f}")

    # ---------------- plots
    fig, ax = plt.subplots(1, 3, figsize=(15, 4))
    names = [SCHEDULER_NAMES[k] for k in sched]
    width = 0.8 / args.ues
    for i in range(args.ues):
        ax[0].bar(np.arange(len(sched)) + (i - args.ues / 2 + 0.5) * width,
                  [np.sort(r["throughput_mbps"])[i] for r in full.values()], width, color="tab:blue")
    ax[0].set_xticks(range(len(sched)), names)
    ax[0].set(ylabel="Mbit/s", title="Full buffer: throughput of each UE (sorted)")
    for r, name in zip(sched.values(), names):
        lat = np.sort(r["latencies_s"]) * 1e3
        ax[1].plot(lat, np.linspace(0, 1, len(lat)), label=name)
    ax[1].set(xscale="log", xlabel="packet latency [ms]", ylabel="share of delivered packets",
              title=f"Latency distribution at {args.load} Mbit/s per UE"); ax[1].legend(fontsize=8)
    ax[2].bar(names, [r["loss_pct"] for r in sched.values()], color="tab:red")
    ax[2].set(ylabel="%", title=f"Packet loss at {args.load} Mbit/s per UE")
    for a in ax: a.grid(alpha=.3)
    fig.tight_layout(); fig.savefig(os.path.join(OUT, "1_scheduler_comparison.png"), dpi=130); plt.close(fig)

    tl = ho[(3.0, 0.160)]["timeline"]
    fig, ax = plt.subplots(figsize=(11, 4.5))
    colours = ("tab:blue", "tab:orange", "tab:green")
    for i in range(min(args.ues, 6)):
        ax.scatter(tl["t"], tl["position"][:, i], c=[colours[c % 3] for c in tl["serving"][:, i]], s=3)
    for x in (500, 1500):
        ax.axhline(x, color="gray", ls=":", lw=.8)
    ax.scatter([], [], c="tab:blue", label="served by Tower A (0 m)")
    ax.scatter([], [], c="tab:orange", label="served by Tower B (1000 m)")
    ax.scatter([], [], c="tab:green", label="served by Tower C (2000 m)")
    ax.set(xlabel="time [s]", ylabel="position on the road [m]",
           title="UE tracks coloured by serving cell (first 6 UEs, dotted: cell midpoints)")
    ax.legend(fontsize=8, loc="center right"); ax.grid(alpha=.3); fig.tight_layout()
    fig.savefig(os.path.join(OUT, "2_handover_tracks.png"), dpi=130); plt.close(fig)

    fig, ax = plt.subplots(figsize=(8, 3.8))
    labels = [f"{h:.0f} dB\n{t * 1e3:.0f} ms" for h, t in ho]
    x = np.arange(len(ho))
    ax.bar(x - 0.2, [r["handovers"] for r in ho.values()], 0.4, label="handovers")
    ax.bar(x + 0.2, [r["ping_pongs"] for r in ho.values()], 0.4, label="ping-pongs")
    ax.set_xticks(x, labels)
    ax.set(yscale="symlog", ylabel="count", xlabel="hysteresis / time-to-trigger",
           title="Handover count against hysteresis and time-to-trigger")
    ax.legend(); ax.grid(alpha=.3); fig.tight_layout()
    fig.savefig(os.path.join(OUT, "3_handover_parameters.png"), dpi=130); plt.close(fig)

    with open(os.path.join(OUT, "summary.txt"), "w") as f:
        f.write("\n".join(lines) + "\n")
    print(f"\nPlots and summary written to {OUT}")


if __name__ == "__main__":
    main()
