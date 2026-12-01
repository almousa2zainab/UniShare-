
from rfid_reader import read_rfid

print("UniShare RFID Integration Test")
print("Please scan your card...")

uid = read_rfid(timeout=30)

if uid:
    print("RFID received successfully:", uid)
else:
    print("No card detected or connection failed.")
