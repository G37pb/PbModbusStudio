def crc16(data):
    """Modbus CRC，线上低字节在前。"""
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ (0xA001 if crc & 1 else 0)
    return crc

def seal(data):
    return bytes(data) + crc16(data).to_bytes(2, 'little')

def valid(frame):
    return len(frame) >= 4 and crc16(frame[:-2]) == int.from_bytes(frame[-2:], 'little')
