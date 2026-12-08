"""Radio model: path loss, noise and the SINR-to-rate mapping.

Numbers follow the 3GPP TR 36.942 macro-cell assumptions for a 10 MHz carrier at 2 GHz.
"""
import math

import numpy as np

TTI = 1e-3                      # scheduling interval: one LTE subframe [s]
BANDWIDTH_HZ = 50 * 180e3       # 10 MHz carrier = 50 resource blocks of 180 kHz
TX_POWER_DBM = 46.0             # macro eNodeB transmit power
NOISE_FIGURE_DB = 9.0
NOISE_DBM = -174 + 10 * math.log10(BANDWIDTH_HZ) + NOISE_FIGURE_DB
NOISE_MW = 10 ** (NOISE_DBM / 10)
ANTENNA_HEIGHT_M = 30.0         # eNodeB antenna height above the UE
MIN_DISTANCE_M = 35.0           # the path-loss model is not valid closer than this

SE_ATTENUATION = 0.6            # implementation loss against the Shannon bound
SE_MAX = 4.4                    # bit/s/Hz, 64-QAM ceiling
SINR_MIN = 10 ** (-10 / 10)     # below -10 dB nothing can be decoded


def path_loss_db(distance_m):
    """Macro-cell urban path loss, L = 128.1 + 37.6 log10(d / km)."""
    d = np.maximum(distance_m, MIN_DISTANCE_M)
    return 128.1 + 37.6 * np.log10(d / 1000)


def rx_power_dbm(distance_m):
    return TX_POWER_DBM - path_loss_db(distance_m)


def spectral_efficiency(sinr):
    """Attenuated and truncated Shannon bound [bit/s/Hz] for a linear SINR."""
    if sinr < SINR_MIN:
        return 0.0
    return min(SE_ATTENUATION * math.log2(1 + sinr), SE_MAX)


def bits_per_tti(sinr):
    """Bits one UE can receive in one TTI when it is given the whole carrier."""
    return spectral_efficiency(sinr) * BANDWIDTH_HZ * TTI
