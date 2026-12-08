import assert from 'node:assert/strict';
import test from 'node:test';
import {crc16,encodeLedFrame,decodeLedFrame,TelemetryDecoder,newerSequence} from '../web/pocket/protocol.mjs';
import {MotionMapper} from '../web/pocket/motion.mjs';
import {dimRgb,previewFallback} from '../web/pocket/led.mjs';
const imu=(seq,extra={})=>JSON.stringify({v:1,type:'imu',seq,ms:seq,roll:10,pitch:-20,yawRate:50,shake:false,touch:0,boot:false,...extra})+'\n';
test('CRC reference and LED frame roundtrip',()=>{
  assert.equal(crc16(new TextEncoder().encode('123456789')),0x29b1);
  const rgb=Uint8Array.from({length:192},(_,i)=>i),frame=encodeLedFrame(rgb,65535);
  assert.equal(frame.length,202);assert.deepEqual(decodeLedFrame(frame).rgb,rgb);
  assert.equal(decodeLedFrame(frame).seq,65535);frame[20]^=1;assert.equal(decodeLedFrame(frame),null);
});
test('fragmentation, stale packets, rollover, malformed input',()=>{
  const d=new TelemetryDecoder(),enc=new TextEncoder(),b=enc.encode(imu(65535));
  assert.deepEqual(d.push(b.slice(0,6)),[]);assert.equal(d.push(b.slice(6)).length,1);
  assert.deepEqual(d.push(enc.encode(imu(0)+imu(0)+imu(1))).map(x=>x.seq),[0,1]);
  assert.equal(d.stale,1);assert.equal(newerSequence(65535,1),false);
  assert.deepEqual(d.push(enc.encode('{invalid}\n')) ,[]);
  assert.deepEqual(d.push(enc.encode(imu(2,{roll:999}))),[]);
  d.push(enc.encode('a'.repeat(600)));assert.ok(d.pending.length<=512);
});
test('motion smoothing, recenter and gesture edges',()=>{
  const m=new MotionMapper(),raw=(extra={})=>({roll:35,pitch:35,yawRate:400,shake:false,touch:0,boot:false,...extra});
  assert.ok(m.update(raw(),100).motion.x>0);
  assert.equal(m.update(raw({boot:true}),150).recenter,true);
  const shot=m.update(raw({boot:false,shake:true,touch:3}),200);
  assert.equal(shot.shake,true);assert.equal(shot.next,true);assert.equal(shot.previous,true);
  assert.equal(m.update(raw({shake:true,touch:3}),220).shake,false);
  assert.equal(m.idle().magnitude,0);
});
test('LED brightness bounded with procedural fallback',()=>{
  const rgb=previewFallback({x:0,y:0,twist:0},4);assert.equal(rgb.length,192);
  assert.ok(Math.max(...dimRgb(Uint8Array.from({length:192},()=>255)))<=46);
  assert.throws(()=>dimRgb(rgb,1));
});

test('overlong telemetry discards the complete bad line and resumes at delimiter',()=>{
  const d=new TelemetryDecoder(),e=new TextEncoder();
  d.push(e.encode('x'.repeat(600)));
  assert.deepEqual(d.push(e.encode(imu(4))),[]);
  assert.deepEqual(d.push(e.encode(imu(5))).map(x=>x.seq),[5]);
  assert.ok(d.invalid>=1);
});

test('malformed UTF-8 and discarded records do not swallow subsequent valid lines',()=>{
  const d=new TelemetryDecoder(),enc=new TextEncoder();
  const tail=enc.encode(imu(1));
  const chunk=new Uint8Array(tail.length+3);chunk.set([0xff,0x80,10]);chunk.set(tail,3);
  assert.deepEqual(d.push(chunk).map(frame=>frame.seq),[1]);
  assert.equal(d.invalid,1);
  // Every split of a complete packet is equivalent, including UTF-8 split
  // points in ignored extension fields.
  const wire=enc.encode(imu(2,{note:'aé☀'}));
  for(let split=0;split<=wire.length;split++){
    const parser=new TelemetryDecoder();
    const frames=[...parser.push(wire.slice(0,split)),...parser.push(wire.slice(split))];
    assert.equal(frames.length,1);assert.equal(frames[0].seq,2);
    assert.equal('note' in frames[0],false);
  }
});

test('BOM-prefixed telemetry is rejected across byte splits and cannot reset sequence history',()=>{
  const enc=new TextEncoder(),hello='{"v":1,"type":"hello","device":"PocketPlasma-S3","leds":64}\n';
  for(const split of [0,1,2,3]){
    const d=new TelemetryDecoder();
    assert.equal(d.push(enc.encode(imu(500))).length,1);
    const wire=enc.encode('\ufeff'+hello+imu(1)+'\ufeff'+imu(501)+imu(502));
    const received=[...d.push(wire.slice(0,split)),...d.push(wire.slice(split))];
    assert.deepEqual(received.map(frame=>frame.seq),[502]);
    assert.equal(d.invalid,2);assert.equal(d.stale,1);
    assert.deepEqual(d.push(enc.encode(hello+imu(0))).map(frame=>frame.type),['hello','imu']);
    // U+FEFF inside a JSON string is data, not a record prefix.
    assert.equal(d.push(enc.encode(imu(1,{note:'a\ufeffb'}))).length,1);
  }
});

test('the 512-byte telemetry limit includes CR in CRLF but excludes LF',()=>{
  const enc=new TextEncoder(),body=enc.encode(imu(1,{note:'é☀'}).trimEnd());
  for(const size of [512,513])for(const crlf of [false,true]){
    const d=new TelemetryDecoder(),wire=new Uint8Array(size+1).fill(32);
    wire.set(body);if(crlf)wire[size-1]=13;wire[size]=10;
    assert.deepEqual(d.push(wire).map(frame=>frame.seq),size===512?[1]:[]);
    assert.equal(d.invalid,size===512?0:1);
    assert.deepEqual(d.push(enc.encode(imu(2))).map(frame=>frame.seq),[2]);
  }
});

test('8192-byte reads retain following valid lines and oversized chunks resynchronise at LF',()=>{
  const enc=new TextEncoder(),tail=enc.encode(imu(7));
  for(const size of [8192,8193]){
    const d=new TelemetryDecoder(),wire=new Uint8Array(size).fill(120);
    wire[size-tail.length-1]=10;wire.set(tail,size-tail.length);
    assert.deepEqual(d.push(wire).map(frame=>frame.seq),size===8192?[7]:[]);
    assert.equal(d.invalid,1);
    assert.deepEqual(d.push(enc.encode(imu(8))).map(frame=>frame.seq),[8]);
  }
  const d=new TelemetryDecoder();
  d.push(enc.encode('{'));d.push(new Uint8Array(8193).fill(120));
  assert.deepEqual(d.push(enc.encode(imu(8))),[]);
  assert.deepEqual(d.push(enc.encode(imu(9))).map(frame=>frame.seq),[9]);
  assert.equal(d.invalid,1);
});

test('the latest Hello survives a full telemetry delivery budget with the newest following IMUs',()=>{
  const d=new TelemetryDecoder(),enc=new TextEncoder();
  const hello='{"v":1,"type":"hello","device":"PocketPlasma-S3","leds":64}\n';
  const wire=enc.encode(hello+Array.from({length:66},(_,seq)=>imu(seq)).join(''));
  assert.ok(wire.length<=8192,'exercise delivery coalescing within the valid chunk limit');
  const frames=d.push(wire);
  assert.equal(frames.length,64);assert.equal(frames[0].type,'hello');
  assert.deepEqual(frames.slice(1).map(frame=>frame.seq),Array.from({length:63},(_,index)=>index+3));
  assert.equal(d.accepted,67);assert.equal(d.invalid,0);assert.equal(d.stale,0);
});

test('a later Hello supersedes earlier session delivery items in the same read',()=>{
  const d=new TelemetryDecoder(),enc=new TextEncoder();
  const hello='{"v":1,"type":"hello","device":"PocketPlasma-S3","leds":64}\n';
  const frames=d.push(enc.encode(imu(400)+hello+imu(1)+imu(2)+hello+imu(0)+imu(1)));
  assert.deepEqual(frames.map(frame=>frame.type),['hello','imu','imu']);
  assert.deepEqual(frames.slice(1).map(frame=>frame.seq),[0,1]);
  assert.equal(d.accepted,7);assert.equal(d.stale,0);
  assert.deepEqual(d.push(enc.encode(imu(2))).map(frame=>frame.seq),[2]);
});

test('the bounded IMU-only delivery keeps wraparound ordering and sequence validation',()=>{
  const d=new TelemetryDecoder(),enc=new TextEncoder();
  const sequences=Array.from({length:66},(_,index)=>(65520+index)&65535);
  const wire=enc.encode(sequences.map(seq=>imu(seq,{ms:0})).join(''));
  assert.ok(wire.length<=8192);
  assert.deepEqual(d.push(wire).map(frame=>frame.seq),sequences.slice(-64));
  assert.equal(d.accepted,66);assert.equal(d.stale,0);
  const last=sequences.at(-1);
  assert.deepEqual(d.push(enc.encode(imu(last)+imu(65535)+imu(last+1))).map(frame=>frame.seq),[last+1]);
  assert.equal(d.stale,2);
});

test('telemetry rejects oversized byte-lines, resumes at delimiters, and resets sequence only on valid Hello',()=>{
  const d=new TelemetryDecoder(),enc=new TextEncoder();
  assert.equal(d.push(enc.encode(imu(500))).length,1);
  assert.equal(d.push(enc.encode(imu(1))).length,0);
  assert.equal(d.push(enc.encode('{"v":1,"type":"hello","device":"other","leds":64}\n')).length,0);
  assert.equal(d.push(enc.encode(imu(1))).length,0);
  assert.equal(d.push(enc.encode('{"v":1,"type":"hello","device":"PocketPlasma-S3","leds":64}\n'+imu(1))).length,2);
  const byteLong=imu(2,{note:'é'.repeat(200)});
  assert.ok(enc.encode(byteLong).length>512);
  assert.equal(d.push(enc.encode(byteLong+imu(3))).at(-1).seq,3);
  assert.ok(d.pending.length<=512);
  assert.throws(()=>new MotionMapper([]));
  assert.throws(()=>new MotionMapper().center({pitch:10000,roll:0}));
  assert.throws(()=>new MotionMapper().update({pitch:181,roll:0,yawRate:0},0));
});
