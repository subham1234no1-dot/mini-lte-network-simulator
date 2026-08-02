import time

class Packet:
    def __init__(self, packet_id, source):
        self.packet_id = packet_id
        self.source = source
        self.created_time = time.time()

    def __str__(self):
        return f"Packet-{self.packet_id} from {self.source}"