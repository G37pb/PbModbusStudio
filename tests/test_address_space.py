import struct
import time
import unittest
from unittest.mock import patch
from core.address_space import SparseData
from core.crc16 import seal, valid
from core.modbus_rtu import request, parse_response
from core.slave import Device, SlaveBank
from ui.sakura import App


class AddressSpaceTests(unittest.TestCase):
    def setUp(self):
        self.bank = SlaveBank()
        self.bank.devices = {1: Device()}

    def response(self, frame):
        response, _ = self.bank.handle(frame)
        self.assertIsNotNone(response)
        self.assertTrue(valid(response))
        return response

    def test_read_5200_six_exact_frame_and_crc(self):
        values = [1, 2, 0, 0x1234, 0x8000, 0xFFFF]
        self.bank.devices[1].holding[5200:5206] = values
        frame = bytes.fromhex('01 03 14 50 00 06 C0 29')
        response = self.response(frame)
        self.assertEqual(len(response), 17)  # header 3 + data 12 + CRC 2.
        self.assertEqual(response, seal(bytes.fromhex('01 03 0C 00 01 00 02 00 00 12 34 80 00 FF FF')))
        self.assertEqual(parse_response(response, frame), values)

    def test_four_areas_high_addresses_and_sparse_defaults(self):
        for fc, name in ((1, 'coils'), (2, 'discrete'), (3, 'holding'), (4, 'inputs')):
            with self.subTest(fc=fc):
                area = getattr(self.bank.devices[1], name)
                before = area.stored_count
                frame = request(1, fc, 5200, 6)
                self.assertEqual(parse_response(self.response(frame), frame), [0]*6)
                self.assertEqual(area.stored_count, before)
                area[65535] = 1
                frame = request(1, fc, 65535, 1)
                self.assertEqual(parse_response(self.response(frame), frame), [1])

    def test_single_and_multiple_writes_at_upper_boundary(self):
        for w, r, address, values in ((5, 1, 65535, [1]), (6, 3, 65535, [0xABCD]),
                                     (15, 1, 65527, [1,0,1,0,1,0,1,0,1]),
                                     (16, 3, 65534, [0x1234, 0xFFFF])):
            with self.subTest(fc=w):
                frame = request(1, w, address, values=values)
                parse_response(self.response(frame), frame)
                frame = request(1, r, address, len(values))
                self.assertEqual(parse_response(self.response(frame), frame), values)

    def test_cross_boundary_returns_exception_without_partial_writes(self):
        for fc in (1, 2, 3, 4, 15, 16):
            body = struct.pack('>BBHH', 1, fc, 65535, 2)
            if fc == 15: body += b'\x01\x03'
            if fc == 16: body += b'\x04\x00\x01\x00\x02'
            self.assertEqual(self.response(seal(body))[:3], bytes([1, fc | 128, 2]))
            self.assertEqual(self.bank.devices[1].coils[65535], 0)
            self.assertEqual(self.bank.devices[1].holding[65535], 0)

    def test_sparse_zero_removal_and_atomic_validation(self):
        area = SparseData()
        area[65535] = 42
        self.assertEqual(area.stored_count, 1)
        area[65535] = 0
        self.assertEqual(area.stored_count, 0)
        for address in (-1, 65536):
            with self.assertRaises(IndexError): area[address] = 1
        with self.assertRaises(ValueError): area[5200:5202] = [1, 65536]
        self.assertEqual(area[5200:5202], [0, 0])

    def test_response_switch_and_fault_injection(self):
        device = self.bank.devices[1]
        frame = request(1, 3, 5200, 6)
        device.online = False
        self.assertIsNone(self.bank.handle(frame)[0])
        device.online = True; device.fault_enabled = True; device.fault = 'CRC 错误'
        self.assertFalse(valid(self.bank.handle(frame)[0]))

    def test_malformed_write_does_not_modify_data(self):
        for body in ('01 10 14 50 00 02 02 00 01', '01 0F 14 50 00 09 01 FF', '01 06 14 50 00 01 00'):
            self.assertEqual(self.response(seal(bytes.fromhex(body)))[2], 3)
            self.assertEqual(self.bank.devices[1].holding[5200], 0)
            self.assertEqual(self.bank.devices[1].coils[5200], 0)


class AddressPageTests(unittest.TestCase):
    def test_jump_edit_pages_and_device_isolation(self):
        with patch('core.serial_transport.serial.Serial', side_effect=AssertionError('Physical serial forbidden')):
            app = App(); app.withdraw()
            try:
                app.add_virtual(1)
                self.assertEqual(len(app.regtable.get_children()), 64)
                for name in ('线圈', '离散输入', '保持寄存器', '输入寄存器'):
                    app.table.set(name); app.register_start.set('5200'); app.jump_registers()
                    self.assertEqual(app.regtable.get_children()[0], '5200')
                    app.da.set('5200'); app.dv.set('1'); app.edit_device()
                    self.assertEqual(app.regtable.item('5200', 'values')[-1], '1')
                app.move_register_page(1)
                self.assertEqual(app.regtable.get_children()[0], '5264')
                app.move_register_page(-1)
                self.assertEqual(app.regtable.get_children()[0], '5200')
                app.register_start.set('0xFFFF'); app.jump_registers()
                self.assertEqual(app.regtable.get_children(), ('65535',))
                app.da.set('65535'); app.dv.set('65535'); app.edit_device()
                self.assertEqual(app.bank.devices[1].inputs[65535], 65535)
                app.move_register_page(1)
                self.assertEqual(app.regtable.get_children(), ('65535',))
                with patch('ui.tools_pages.messagebox.showerror') as error:
                    app.register_start.set('65536'); app.jump_registers()
                    app.da.set('65536'); app.edit_device()
                    self.assertEqual(error.call_count, 2)
                app.add_virtual(2)
                self.assertEqual(app.bank.devices[2].inputs.stored_count, 0)
                self.assertEqual(app.bank.devices[1].inputs[5200], 1)
                self.assertIsNone(app.transport)
            finally:
                app.close(); end = time.monotonic() + .2
                while time.monotonic() < end:
                    try: app.update()
                    except Exception: break
                    time.sleep(.01)
