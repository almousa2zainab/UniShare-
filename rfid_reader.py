
import serial
import time

SERIAL_PORT = "COM4"
BAUD_RATE = 9600


def read_rfid(timeout=30):
    """
    Wait for one RFID card.
    Returns the UID or None if timeout expires.
    """

    try:
        with serial.Serial(
            SERIAL_PORT,
            BAUD_RATE,
            timeout=1
        ) as arduino:

            time.sleep(2)
            start_time = time.time()

            while time.time() - start_time < timeout:

                line = arduino.readline().decode(
                    "utf-8",
                    errors="ignore"
                ).strip()

                if line.startswith("Card UID:"):
                    uid = line.split(":", 1)[1].strip()
                    if uid:
                        return uid

            return None

    except serial.SerialException as error:
        print(f"RFID connection error: {error}")
        return None


if __name__ == "__main__":

    print("RFID Reader Started")
    print("Press Ctrl+C to stop.\n")

    try:
        while True:
            print("Waiting for RFID card...")

            uid = read_rfid()

            if uid:
                print(f"Detected UID: {uid}\n")
            else:
                print("No card detected. Try again.\n")

    except KeyboardInterrupt:
        print("\nRFID Reader Stopped.")
