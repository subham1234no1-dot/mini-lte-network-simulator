from packet import Packet


class UE:
    """User equipment moving along a road, with its traffic and its own statistics."""

    def __init__(self, name, position, speed=0.0, packet_bits=12_000):
        self.name = name
        self.position = position             # [m]
        self.speed = speed                   # [m/s], sign gives the direction
        self.packet_bits = packet_bits
        self.packet_count = 0

        # radio state
        self.serving = None                  # eNodeB the UE is connected to
        self.avg_rate = 1.0                  # proportional-fair average [bit/TTI]
        self.interrupted_until = 0.0         # no data while a handover is executing
        self.ho_candidate = None             # neighbour currently better than serving
        self.ho_candidate_since = 0.0
        self.previous_cell = None
        self.last_handover_time = float("-inf")

        # statistics
        self.delivered_bits = 0
        self.latencies = []                  # one entry per delivered packet [s]
        self.lost_overflow = 0               # dropped because the eNodeB buffer was full
        self.lost_expired = 0                # dropped by the discard timer
        self.handovers = 0
        self.ping_pongs = 0

    def generate_packet(self, now=0.0):
        self.packet_count += 1
        return Packet(self.packet_count, self.name, now, self.packet_bits)

    def move(self, dt, x_min=float("-inf"), x_max=float("inf")):
        """Advance by speed * dt and turn around at the ends of the road."""
        self.position += self.speed * dt
        if self.position > x_max:
            self.position = 2 * x_max - self.position
            self.speed = -self.speed
        elif self.position < x_min:
            self.position = 2 * x_min - self.position
            self.speed = -self.speed

    def __repr__(self):
        return self.name
