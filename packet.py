class Packet:
    """A downlink IP packet waiting in an eNodeB queue. Times are simulation seconds."""

    def __init__(self, packet_id, source, created_time=0.0, size_bits=12_000):
        self.packet_id = packet_id
        self.source = source
        self.created_time = created_time
        self.size_bits = size_bits
        self.remaining_bits = size_bits      # a packet can span several TTIs

    def __str__(self):
        return f"Packet-{self.packet_id} from {self.source}"
