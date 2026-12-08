import unittest
from unittest.mock import patch
from tools.serial_bridge import crc16,valid_led_frame,FRAME_SIZE

class BridgeTests(unittest.TestCase):
    def test_listing_ports_does_not_start_or_select_a_bridge_session(self):
        from tools.serial_bridge import main
        with patch('tools.serial_bridge.print_available_ports') as listing, \
                patch('tools.serial_bridge.serve') as server:
            main(['--list-ports'])
            listing.assert_called_once_with()
            server.assert_not_called()

    def test_crc_reference(self):
        self.assertEqual(crc16(b'123456789'),0x29b1)
    def test_binary_frame_validation(self):
        header=bytes((0xa5,0x5a,1,0x4c,0x34,0x12,192,0))
        body=bytes(range(192))
        message=header+body+crc16((header+body)[2:]).to_bytes(2,'little')
        self.assertEqual(len(message),FRAME_SIZE)
        self.assertTrue(valid_led_frame(message))
        self.assertFalse(valid_led_frame(message[:-1]+b'\x00'))

import asyncio
import json
import queue
import threading
from tools.serial_bridge import (TelemetryDecoder, TelemetrySlot, LatestSlot,
                                 session, validate_telemetry, web_origins)


def imu(sequence=1, **overrides):
    value=dict(v=1,type='imu',seq=sequence,ms=sequence,pitch=0,roll=12,yawRate=0,
               shake=False,touch=0,boot=False)
    value.update(overrides)
    return value


def line(value):
    return json.dumps(value,separators=(',',':')).encode()+b'\n'


def led_frame(sequence):
    body=bytes((0xa5,0x5a,1,0x4c,sequence&255,sequence>>8,192,0))+bytes(range(192))
    return body+crc16(body[2:]).to_bytes(2,'little')


class TelemetryTests(unittest.TestCase):
    def test_complete_typed_schema_and_canonical_output(self):
        for override in (dict(seq=True),dict(touch=False),dict(boot=1),dict(shake=0),
                         dict(pitch='1'),dict(pitch=float('nan')),dict(roll=181),
                         dict(yawRate=4001),dict(ms=-1),dict(v=True),dict(seq=1.5)):
            self.assertIsNone(validate_telemetry(imu(**override)),override)
        value=validate_telemetry(imu(seq=1.0,extension={'ignore':True}))
        self.assertEqual(value['seq'],1)
        self.assertNotIn('extension',value)
        self.assertIsNone(validate_telemetry(imu(pitch=10**1000)))

    def test_fragmentation_overlong_lines_utf8_and_reboot(self):
        wire=line(imu())
        for at in range(len(wire)+1):
            decoder=TelemetryDecoder()
            output=decoder.feed(wire[:at])+decoder.feed(wire[at:])
            self.assertEqual([value['seq'] for value in output],[1])
        decoder=TelemetryDecoder()
        self.assertEqual(decoder.feed(b'x'*600+line(imu(1))),[])
        self.assertEqual([v['seq'] for v in decoder.feed(b'\xff\n'+line(imu(2)))],[2])
        self.assertEqual(decoder.feed(line(imu(1))),[])
        hello=dict(v=1,type='hello',device='PocketPlasma-S3',leds=64)
        output=decoder.feed(line(hello)+line(imu(0)))
        self.assertEqual([v['type'] for v in output],['hello','imu'])
        self.assertLessEqual(len(decoder.pending),512)
        self.assertEqual(decoder.feed(b'{"v":NaN}\n'),[])

    def test_bom_prefix_is_rejected_without_resetting_sequence_history(self):
        hello=line(dict(v=1,type='hello',device='PocketPlasma-S3',leds=64))
        bom=b'\xef\xbb\xbf'
        for split in (0,1,2,3):
            decoder=TelemetryDecoder()
            self.assertEqual(len(decoder.feed(line(imu(500)))),1)
            wire=bom+hello+line(imu(1))+bom+line(imu(501))+line(imu(502))
            received=decoder.feed(wire[:split])+decoder.feed(wire[split:])
            self.assertEqual([frame['seq'] for frame in received],[502])
            self.assertEqual((decoder.invalid,decoder.stale),(2,1))
            self.assertEqual([frame['type'] for frame in decoder.feed(hello+line(imu(0)))],['hello','imu'])
            self.assertEqual(len(decoder.feed(line(imu(1,note='a\ufeffb')))),1)

    def test_512_byte_limit_includes_cr_but_excludes_lf(self):
        body=json.dumps(imu(note='é☀'),ensure_ascii=False,separators=(',',':')).encode('utf-8')
        for size in (512,513):
            for crlf in (False,True):
                decoder=TelemetryDecoder()
                wire=body+b' '*(size-len(body)-int(crlf))+(b'\r' if crlf else b'')+b'\n'
                self.assertEqual(len(wire),size+1)
                self.assertEqual([frame['seq'] for frame in decoder.feed(wire)],[1] if size==512 else [])
                self.assertEqual(decoder.invalid,0 if size==512 else 1)
                self.assertEqual([frame['seq'] for frame in decoder.feed(line(imu(2)))],[2])

    def test_chunk_boundaries_preserve_delimiter_recovery(self):
        tail=line(imu(7))
        for size in (8192,8193):
            decoder=TelemetryDecoder()
            wire=b'x'*(size-len(tail)-1)+b'\n'+tail
            self.assertEqual([frame['seq'] for frame in decoder.feed(wire)],[7] if size==8192 else [])
            self.assertEqual(decoder.invalid,1)
            self.assertEqual([frame['seq'] for frame in decoder.feed(line(imu(8)))],[8])
        decoder=TelemetryDecoder()
        decoder.feed(b'{');decoder.feed(b'x'*8193)
        self.assertEqual(decoder.feed(line(imu(8))),[])
        self.assertEqual([frame['seq'] for frame in decoder.feed(line(imu(9)))],[9])
        self.assertEqual(decoder.invalid,1)

    def test_loopback_origin_port_contract(self):
        self.assertEqual(web_origins(8000),('http://localhost:8000','http://127.0.0.1:8000'))
        self.assertEqual(web_origins(8123),('http://localhost:8123','http://127.0.0.1:8123'))
        self.assertEqual(web_origins(80),('http://localhost','http://127.0.0.1'))
        for value in (0,-1,65536,True,'8000'):
            with self.assertRaises(ValueError):web_origins(value)


class FakeSerial:
    def __init__(self,hold_write=False):
        self.incoming=queue.Queue()
        self.remaining=b''
        self.writes=[]
        self.writing=threading.Event()
        self.write_gate=threading.Event()
        if not hold_write:self.write_gate.set()
        self.cancelled=False
        self.read_bytes=0

    def read(self,size):
        if not self.remaining:
            try:self.remaining=self.incoming.get(timeout=.01)
            except queue.Empty:return b''
        result,self.remaining=self.remaining[:size],self.remaining[size:]
        self.read_bytes+=len(result)
        return result

    def write(self,value):
        self.writes.append(value)
        self.writing.set()
        if not self.write_gate.wait(timeout=1):raise OSError('write timeout')
        return len(value)

    def cancel_read(self):
        self.cancelled=True
        self.incoming.put(b'')

    def cancel_write(self):
        self.write_gate.set()


class FakeSocket:
    def __init__(self,hold_send=False):
        self.incoming=asyncio.Queue()
        self.sent=[]
        self.send_gate=asyncio.Event()
        if not hold_send:self.send_gate.set()
        self.close_code=None

    async def send(self,value):
        self.sent.append(value)
        await self.send_gate.wait()

    async def close(self,code,reason):
        self.close_code=code
        await self.incoming.put(None)

    async def __aiter__(self):
        while True:
            value=await self.incoming.get()
            if value is None:return
            yield value


async def until(predicate,seconds=2):
    async with asyncio.timeout(seconds):
        while not predicate():await asyncio.sleep(.002)


class BridgeSessionTests(unittest.IsolatedAsyncioTestCase):
    async def test_slots_preserve_hello_and_only_the_latest_unsent_state(self):
        telemetry=TelemetrySlot()
        hello=dict(v=1,type='hello',device='PocketPlasma-S3',leds=64)
        telemetry.put(hello)
        for sequence in range(10000):telemetry.put(imu(sequence))
        self.assertEqual(await telemetry.take(),hello)
        self.assertEqual((await telemetry.take())['seq'],9999)
        self.assertFalse(telemetry.ready.is_set())
        self.assertEqual(telemetry.replaced,9999)
        led=LatestSlot()
        for sequence in range(10000):led.put(sequence)
        self.assertEqual(await led.take(),9999)
        self.assertEqual(led.replaced,9999)

    async def test_blocked_serial_writer_coalesces_and_joins_before_session_exit(self):
        port=FakeSerial(hold_write=True);ws=FakeSocket();stats={}
        running=asyncio.create_task(session(ws,port,stats))
        await ws.incoming.put(led_frame(1))
        await until(port.writing.is_set)
        for sequence in range(2,201):await ws.incoming.put(led_frame(sequence))
        await asyncio.sleep(.01)
        port.write_gate.set()
        await until(lambda:len(port.writes)==2)
        self.assertEqual([int.from_bytes(value[4:6],'little') for value in port.writes],[1,200])
        await ws.incoming.put(None)
        await asyncio.wait_for(running,1)
        self.assertEqual(stats['led_replaced'],198)
        self.assertTrue(port.cancelled)

    async def test_slow_browser_cannot_stop_serial_drain_or_build_a_motion_backlog(self):
        port=FakeSerial();ws=FakeSocket(hold_send=True);stats={}
        running=asyncio.create_task(session(ws,port,stats))
        hello=line(dict(v=1,type='hello',device='PocketPlasma-S3',leds=64))
        port.incoming.put(hello)
        await until(lambda:len(ws.sent)==1)
        samples=b''.join(line(imu(sequence)) for sequence in range(1,201))
        port.incoming.put(samples)
        await until(lambda:port.read_bytes>=len(hello)+len(samples))
        ws.send_gate.set()
        await until(lambda:len(ws.sent)>=2)
        await ws.incoming.put(None)
        await asyncio.wait_for(running,1)
        self.assertEqual(json.loads(ws.sent[-1])['seq'],200)
        self.assertGreaterEqual(stats['telemetry_replaced'],198)
        self.assertLessEqual(len(ws.sent),3)

    async def test_invalid_packets_close_cleanly_and_stale_led_packets_are_ignored(self):
        port=FakeSerial();ws=FakeSocket();stats={}
        running=asyncio.create_task(session(ws,port,stats))
        await ws.incoming.put(led_frame(65535))
        await until(lambda:len(port.writes)==1)
        await ws.incoming.put(led_frame(65535))
        await ws.incoming.put(led_frame(0))
        await until(lambda:len(port.writes)==2)
        await ws.incoming.put(b'not a packet')
        await asyncio.wait_for(running,1)
        self.assertEqual(stats['led_stale'],1)
        self.assertEqual(ws.close_code,1008)
        self.assertEqual([int.from_bytes(value[4:6],'little') for value in port.writes],[65535,0])
