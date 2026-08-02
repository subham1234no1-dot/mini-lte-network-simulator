import random
import time

class eNodeB:

    def __init__(self, name, position):
        self.name = name
        self.position = position

        self.queue = []

    def signal_strength(self, ue):
        return max(0, 100 - abs(self.position - ue.position))

    def receive_packet(self, packet):
        self.queue.append(packet)

    def process_packets(self):

        while self.queue:

            packet = self.queue.pop(0)

            delay = random.uniform(0.5, 1.5)

            time.sleep(delay)

            if random.random() < 0.2:

                print(f"{packet} LOST")

            else:

                latency = time.time() - packet.created_time

                print(f"{packet} Delivered")

                print(f"Latency = {latency:.2f} sec\n")