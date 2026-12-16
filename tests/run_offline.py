"""Run every test with a process-wide physical COM open prohibition."""
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
import serial

physical_open_attempts=0

def forbidden_serial(*args,**kwargs):
    global physical_open_attempts
    physical_open_attempts+=1
    raise AssertionError('Physical serial opening is forbidden in offline tests')

if __name__ == '__main__':
    serial.Serial = forbidden_serial
    suite=unittest.defaultTestLoader.discover(str(Path(__file__).resolve().parent))
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    spies=getattr(sys.modules.get('test_bus_monitor'), 'SpySerial', None)
    calls=sum(p.calls.count('WRITE') for p in spies.instances) if spies else 0
    print(f'ZERO-SEND AUDIT: passive write calls={calls}; real serial open attempts={physical_open_attempts}',flush=True)
    sys.exit(not result.wasSuccessful() or calls != 0 or physical_open_attempts != 0)
