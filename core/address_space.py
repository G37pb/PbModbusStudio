ADDRESS_COUNT = 65536


class SparseData:
    """A fixed 16-bit address space; absent entries read as zero."""

    def __init__(self, initial=()):
        self._values = {}
        for address, value in enumerate(initial):
            self[address] = value

    def __len__(self):
        return ADDRESS_COUNT

    @property
    def stored_count(self):
        return len(self._values)

    @staticmethod
    def _address(address):
        if not isinstance(address, int) or not 0 <= address < ADDRESS_COUNT:
            raise IndexError('零基地址必须为 0..65535')
        return address

    @staticmethod
    def _range(key):
        start = 0 if key.start is None else key.start
        stop = ADDRESS_COUNT if key.stop is None else key.stop
        if key.step not in (None, 1) or not 0 <= start <= stop <= ADDRESS_COUNT:
            raise IndexError('地址区间必须位于 0..65535，且不能倒序')
        return range(start, stop)

    def __getitem__(self, key):
        if isinstance(key, slice):
            return [self._values.get(a, 0) for a in self._range(key)]
        return self._values.get(self._address(key), 0)

    def __setitem__(self, key, value):
        if isinstance(key, slice):
            addresses = self._range(key)
            values = list(value)
            if len(values) != len(addresses):
                raise ValueError('写入数量与地址区间不一致')
            if any(not isinstance(v, int) or not 0 <= v <= 65535 for v in values):
                raise ValueError('寄存器值必须为 0..65535')
            for address, item in zip(addresses, values):
                self[address] = item
            return
        address = self._address(key)
        if not isinstance(value, int) or not 0 <= value <= 65535:
            raise ValueError('寄存器值必须为 0..65535')
        if value:
            self._values[address] = value
        else:
            self._values.pop(address, None)


def page_bounds(start, size):
    if not 0 <= start < ADDRESS_COUNT or size not in (16, 32, 64, 128, 256):
        raise ValueError('起始地址须为 0..65535，每页项数须为 16/32/64/128/256')
    return start, min(start + size, ADDRESS_COUNT)
