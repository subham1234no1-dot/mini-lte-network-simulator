from ue import UE
from enodeb import eNodeB

# Towers
towerA = eNodeB("Tower A", 0)
towerB = eNodeB("Tower B", 100)

# Users
ues = [
    UE("UE1", 10),
    UE("UE2", 40),
    UE("UE3", 80)
]

for ue in ues:

    # Choose tower with stronger signal
    if towerA.signal_strength(ue) >= towerB.signal_strength(ue):
        tower = towerA
    else:
        tower = towerB

    print(f"{ue.name} connected to {tower.name}")

    packet = ue.generate_packet()

    tower.receive_packet(packet)

print("\nProcessing Tower A\n")
towerA.process_packets()

print("\nProcessing Tower B\n")
towerB.process_packets()