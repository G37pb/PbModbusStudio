"""Read-only capability. Deliberately has no write/flush/drain/control-line methods."""
import serial

class PassiveSerial:
    tx_bytes = 0
    def __init__(self, port, baud=9600, bits=8, parity='N', stops=1, factory=None):
        factory = serial.Serial if factory is None else factory
        self.__port = factory(port=None, baudrate=baud, bytesize=bits, parity=parity,
                              stopbits=stops, timeout=.01, xonxoff=False, rtscts=False, dsrdtr=False)
        try:
            self.__port.port = port
            self.__port.open()
        except Exception:
            self.__port.close()
            raise
        self.closed = False
    def read(self):
        return self.__port.read(max(1, min(self.__port.in_waiting, 256)))
    def close(self):
        if not self.closed:
            self.__port.close()
            self.closed = True
