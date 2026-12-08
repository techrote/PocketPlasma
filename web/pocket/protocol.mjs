// PocketPlasma serial protocol v1. Pure, host-testable.
export const VERSION=1, LED_BYTES=192, LED_FRAME_BYTES=202;
export const MAX_TELEMETRY_BYTES=512, MAX_TELEMETRY_CHUNK=8192;
export function crc16(buf,start=0,end=buf.length){
  let crc=0xffff;
  for(let i=start;i<end;i++){
    crc^=buf[i]<<8;
    for(let b=0;b<8;b++) crc=(crc&0x8000)?((crc<<1)^0x1021)&65535:(crc<<1)&65535;
  }
  return crc;
}
export function encodeLedFrame(rgb,seq){
  if(!(rgb instanceof Uint8Array)||rgb.length!==LED_BYTES||!Number.isInteger(seq)||seq<0||seq>65535) throw new RangeError('LED frame');
  const out=new Uint8Array(LED_FRAME_BYTES);
  out.set([0xa5,0x5a,1,0x4c,seq&255,seq>>>8,192,0]);out.set(rgb,8);
  const crc=crc16(out,2,200);out[200]=crc&255;out[201]=crc>>>8;return out;
}
export function decodeLedFrame(buf){
  if(!(buf instanceof Uint8Array)||buf.length!==LED_FRAME_BYTES||buf[0]!==0xa5||buf[1]!==0x5a||
     buf[2]!==1||buf[3]!==0x4c||buf[6]!==192||buf[7]!==0)return null;
  const crc=crc16(buf,2,200);
  if(buf[200]!== (crc&255)||buf[201]!==crc>>>8)return null;
  return {seq:buf[4]|buf[5]<<8,rgb:buf.slice(8,200)};
}
export function newerSequence(seq,prev){
  const dist=(seq-prev+65536)&65535;
  return prev===null||(dist>0&&dist<32768);
}
export function validateTelemetry(value){
  if(!value||typeof value!=='object'||Array.isArray(value)||value.v!==VERSION)return null;
  if(value.type==='hello') return value.device==='PocketPlasma-S3'&&value.leds===64?
    {v:VERSION,type:'hello',device:'PocketPlasma-S3',leds:64}:null;
  if(value.type!=='imu'||!Number.isInteger(value.seq)||value.seq<0||value.seq>65535||
     !Number.isInteger(value.ms)||value.ms<0||value.ms>0xffffffff||
     !Number.isInteger(value.touch)||value.touch<0||value.touch>3||
     typeof value.boot!=='boolean'||typeof value.shake!=='boolean')return null;
  for(const [k,limit] of [['pitch',180],['roll',180],['yawRate',4000]]){
    if(typeof value[k]!=='number'||!Number.isFinite(value[k])||Math.abs(value[k])>limit)return null;
  }
  // Keep only the public protocol. Unknown object properties must not become
  // application state or inflate a motion recording.
  return {v:VERSION,type:'imu',seq:value.seq,ms:value.ms,pitch:value.pitch,
    roll:value.roll,yawRate:value.yawRate,shake:value.shake,touch:value.touch,boot:value.boot};
}
export class TelemetryDecoder{
  constructor(){this.invalid=0;this.stale=0;this.accepted=0;this.reset();}
  reset(){
    // Preserve a leading BOM so JSON validation rejects the record, matching
    // the bridge's BOM-free UTF-8 contract instead of silently stripping it.
    this.decoder=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true});
    this.buffer=new Uint8Array(MAX_TELEMETRY_BYTES);
    this.length=0;this.seq=null;this.discard=false;
  }
  get pending(){return new TextDecoder().decode(this.buffer.subarray(0,this.length));}
  push(bytes){
    if(!(bytes instanceof Uint8Array))throw new TypeError('Uint8Array required');
    if(bytes.length>MAX_TELEMETRY_CHUNK){
      this.length=0;this.discard=bytes.at(-1)!==10;this.invalid++;return [];
    }
    const out=[];
    // Frame bytes first, decode UTF-8 only after a newline. A malformed byte in
    // one record cannot swallow a good record later in the same USB read.
    for(const byte of bytes){
      if(byte!==10){
        if(!this.discard){
          if(this.length===MAX_TELEMETRY_BYTES){this.length=0;this.discard=true;this.invalid++;}
          else this.buffer[this.length++]=byte;
        }
        continue;
      }
      if(this.discard){this.discard=false;this.length=0;continue;}
      let value;
      try{value=validateTelemetry(JSON.parse(this.decoder.decode(this.buffer.subarray(0,this.length))));}catch{}
      this.length=0;
      if(!value){this.invalid++;continue;}
      if(value.type==='hello'){
        this.seq=null;this.accepted++;
        // A reboot supersedes earlier delivery items in this read. Preserve
        // its announcement even if following IMUs exceed the output budget.
        out.length=0;out.push(value);continue;
      }
      if(!newerSequence(value.seq,this.seq)){this.stale++;continue;}
      this.seq=value.seq;this.accepted++;out.push(value);
    }
    if(out.length>64&&out[0].type==='hello')return [out[0],...out.slice(-63)];
    return out.slice(-64);
  }
}
