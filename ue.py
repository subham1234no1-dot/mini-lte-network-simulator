from packet import Packet

class UE:

    def __init__(self, name, position):
        self.name = name
        self.position = position
        self.packet_count = 0

    def generate_packet(self):
        self.packet_count += 1
        return Packet(self.packet_count, self.name)

    def move(self, distance):
        self.position += distance