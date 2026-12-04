/* PocketPlasma Studio — real PlasmaTerm worker, optional controller, no hardware required. */
import {MotionMapper,validateMapping,replayMotion} from './motion.mjs';
import {dimRgb,matrixFrame,smoothRgb,paintPreview} from './led.mjs';
import {WebSerialTransport,LocalBridgeTransport} from './transport.mjs';
import {COMPOSITIONS,loadPreset,validatePreset,MotionRecording,download} from './studio.mjs';
const root=document.createElement('section');
root.id='pocket-controller';root.setAttribute('aria-label','PocketPlasma studio');
root.innerHTML=[
 '<header><strong>POCKET // STUDIO</strong><span id="pp-mode">SIM</span><button id="pp-collapse" aria-label="Collapse studio">−</button></header>',
 '<div id="pp-body"><label>COMPOSITION<select id="pp-composition"></select></label>',
 '<div class="pp-row"><button id="pp-stage">Stage view</button><button id="pp-palette">Palette editor</button><button id="pp-shot">Capture PNG</button></div>',
 '<label>Motion intensity <input id="pp-intensity" type="range" min="0" max="2" step=".05"></label>',
 '<label>Field scale <input id="pp-scale" type="range" min=".5" max="2" step=".05"></label>',
 '<div class="pp-row"><button id="pp-usb">Connect USB</button><button id="pp-bridge">Local bridge</button><button id="pp-sim">Simulate / disconnect</button></div>',
 '<label>ROLL <output id="pp-roll-o">0°</output><input id="pp-roll" type="range" min="-45" max="45" value="0"></label>',
 '<label>PITCH <output id="pp-pitch-o">0°</output><input id="pp-pitch" type="range" min="-45" max="45" value="0"></label>',
 '<label>TWIST RATE <output id="pp-twist-o">0°/s</output><input id="pp-twist" type="range" min="-250" max="250" value="0"></label>',
 '<div class="pp-row"><button id="pp-center">Re-centre</button><button id="pp-prev">Prev LUT</button><button id="pp-next">Next LUT</button><button id="pp-shake">Shake!</button></div>',
 '<details><summary>Motion mapping &amp; calibration</summary><div id="pp-mapping"></div><label>Shake action<select id="pp-shake-action"><option value="composition">Next composition</option><option value="palette">Next palette</option><option value="randomize">Randomize</option><option value="off">Disabled</option></select></label><button id="pp-default-map">Reset mapping</button><output id="pp-neutral"></output></details>',
 '<label>Matrix companion<select id="pp-led-mode"><option value="live">Live terminal mirror</option><option value="motion">Motion field</option><option value="palette">Palette animation</option><option value="status">Status</option></select></label>',
 '<div class="pp-preview"><canvas id="pp-led" width="8" height="8" aria-label="Matrix preview"></canvas><div id="pp-status" role="status">Simulator ready<small id="pp-info" style="display:block">No hardware required</small><small id="pp-led-source" style="display:block"></small></div></div>',
 '<div class="pp-row"><button id="pp-record">Record</button><button id="pp-export" disabled>Export motion</button><button id="pp-replay">Replay file</button><input id="pp-file" type="file" accept=".json" hidden></div></div>'
].join('');
document.body.append(root);
const $=id=>root.querySelector('#'+id);
const roll=$('pp-roll'),pitch=$('pp-pitch'),twist=$('pp-twist');
const sliders=[roll,pitch,twist];
let preset=loadPreset(localStorage),mode='sim',device=null,generation=0,mapper=new MotionMapper(preset.mapping);
let raw={roll:0,pitch:0,yawRate:0,boot:false,touch:0,shake:false};
let stale=false,hasSample=false,lastSample=0,lastSim=0,lastLed=0,seq=0,lastMotion=mapper.idle(),count=0,ledSource='procedural fallback',lastRgb=null,applied='',replay=null;
const recording=new MotionRecording();let captured=null;
const status=message=>{$('pp-status').firstChild.textContent=String(message).slice(0,140);};
const plasma=()=>window.__pocketPlasmaBridge;
const persist=()=>{try{localStorage.setItem('pocket-studio-v2',JSON.stringify(preset));}catch{}};
function move(motion){lastMotion=motion;plasma()?.motion(motion);}
function command(name){if(!plasma()?.command(name))status('PlasmaTerm worker not ready');}
function setComposition(id,reset=false){
  preset={...preset,composition:id,mapping:reset?COMPOSITIONS[id].mapping:preset.mapping};
  mapper.configure(preset.mapping);syncControls();persist();applied='';
}
function shake(){
  if(preset.shake==='composition')setComposition((preset.composition+1)%COMPOSITIONS.length,true);
  else if(preset.shake==='palette')command('next');
  else if(preset.shake==='randomize')command('randomize');
}
function onSample(frame,now){
  raw=frame;lastSample=now;hasSample=true;stale=false;recording.capture(frame,now);
  const result=mapper.update(frame,now);move(result.motion);
  if(result.shake)shake();if(result.previous)command('previous');if(result.next)command('next');
  if(result.recenter)status('Neutral orientation captured');
  $('pp-neutral').textContent=' Neutral R '+mapper.neutral.roll.toFixed(1)+'° / P '+mapper.neutral.pitch.toFixed(1)+'°';
  if(mode!=='sim')$('pp-info').textContent='IMU '+(++count)+' · R'+Math.round(frame.roll)+'° P'+Math.round(frame.pitch)+'° Z'+Math.round(frame.yawRate)+'°/s';
}
function resetInput(){
  hasSample=false;stale=mode!=='sim';lastSample=0;count=0;lastRgb=null;
  mapper=new MotionMapper(preset.mapping);move(mapper.idle());
}
function onFrame(frame){
  if(frame.type==='hello'){status('Connected: '+frame.device+' / 64 RGB · waiting for IMU');resetInput();return;}
  if(frame.type==='imu')onSample(frame,performance.now());
}
function updateMode(){
  $('pp-mode').textContent=mode.toUpperCase();
  for(const slider of sliders)slider.disabled=mode!=='sim';
}
function release(){
  const old=device;device=null;generation++;replay=null;
  old?.clearPending?.();if(old)void old.disconnect().catch(()=>{});
  resetInput();
}
function simulate(){
  release();mode='sim';resetInput();updateMode();
  status('Simulator ready · move sliders');$('pp-info').textContent='No hardware required';
}
function callbacks(token){
  return [frame=>{if(token===generation)onFrame(frame);},s=>{if(token===generation)status(s);}];
}
async function connectUsb(){
  if(!WebSerialTransport.supported()){status('WebSerial unavailable in this CEF/browser. Try Local bridge.');return;}
  release();mode='usb';resetInput();updateMode();
  const token=generation,candidate=new WebSerialTransport(...callbacks(token));device=candidate;
  try{
    // requestPort executes during the explicit click, before any await here.
    await candidate.connect();
    if(token!==generation)await candidate.disconnect();
  }catch(error){if(token===generation){simulate();status('USB: '+error.message);}}
}
function connectBridge(){
  release();mode='bridge';resetInput();updateMode();
  const token=generation,candidate=new LocalBridgeTransport(...callbacks(token));device=candidate;
  try{candidate.connect();}catch(error){if(token===generation){simulate();status('Bridge: '+error.message);}}
}
const mapFields=[['deadzone','Dead zone °',0,15,1],['range','Tilt range °',20,90,1],['smoothing','Smoothing ms',20,500,10],['curve','Response curve',.5,3,.1],['roll','Roll gain',-2,2,.1],['pitch','Pitch gain',-2,2,.1],['twist','Twist gain',-2,2,.1]];
for(const c of COMPOSITIONS){const o=document.createElement('option');o.value=c.id;o.textContent=c.name;$('pp-composition').append(o);}
for(const [key,name,min,max,step] of mapFields){
  const label=document.createElement('label');label.textContent=name+' ';
  const input=document.createElement('input');input.id='pp-map-'+key;input.type='range';input.min=min;input.max=max;input.step=step;
  const output=document.createElement('output');output.id='pp-value-'+key;label.append(output,input);$('pp-mapping').append(label);
  input.oninput=()=>{preset={...preset,mapping:validateMapping({...preset.mapping,[key]:Number(input.value)})};mapper.configure(preset.mapping);output.value=input.value;persist();};
}
function syncControls(){
  $('pp-composition').value=String(preset.composition);$('pp-intensity').value=preset.intensity;$('pp-scale').value=preset.scale;
  $('pp-led-mode').value=preset.led;$('pp-shake-action').value=preset.shake;
  for(const [key] of mapFields){$('pp-map-'+key).value=preset.mapping[key];$('pp-value-'+key).value=preset.mapping[key];}
}
$('pp-composition').onchange=()=>setComposition(Number($('pp-composition').value),true);
for(const [key,id] of [['intensity','pp-intensity'],['scale','pp-scale']])$(id).oninput=()=>{preset={...preset,[key]:Number($(id).value)};persist();applied='';};
$('pp-led-mode').onchange=()=>{preset={...preset,led:$('pp-led-mode').value};lastRgb=null;persist();};
$('pp-shake-action').onchange=()=>{preset={...preset,shake:$('pp-shake-action').value};persist();};
$('pp-default-map').onclick=()=>setComposition(preset.composition,true);
$('pp-usb').onclick=()=>{void connectUsb();};$('pp-bridge').onclick=connectBridge;$('pp-sim').onclick=simulate;
$('pp-center').onclick=()=>{mapper.center(raw);move(mapper.idle());status('Neutral captured');};
$('pp-prev').onclick=()=>command('previous');$('pp-next').onclick=()=>command('next');$('pp-shake').onclick=shake;
$('pp-stage').onclick=()=>document.querySelector('#visual-mode')?.click();
$('pp-palette').onclick=()=>document.querySelector('#restore-lut')?.click();
$('pp-collapse').onclick=()=>{const collapsed=root.classList.toggle('collapsed');$('pp-collapse').textContent=collapsed?'+':'−';};
$('pp-shot').onclick=()=>{
  const frame=plasma()?.capture();if(!frame){status('Waiting for a real terminal frame');return;}
  const canvas=document.createElement('canvas');canvas.width=frame.width;canvas.height=frame.height;
  const ctx=canvas.getContext('2d'),image=ctx.createImageData(frame.width,frame.height);
  for(let i=0;i<frame.width*frame.height;i++)image.data.set([...frame.rgb.subarray(i*3,i*3+3),255],i*4);
  ctx.putImageData(image,0,0);canvas.toBlob(blob=>{if(blob)download('pocketplasma.png',blob);});
};
$('pp-record').onclick=()=>{
  if(recording.active){captured=recording.stop();$('pp-record').textContent='Record';$('pp-export').disabled=false;status('Recorded '+captured.frames.length+' samples');}
  else{recording.start(performance.now(),mapper.neutral,preset.mapping);$('pp-record').textContent='Stop recording';$('pp-export').disabled=true;status('Recording motion (maximum 10 minutes)');}
};
$('pp-export').onclick=()=>{if(captured)download('pocket-motion.json',new Blob([JSON.stringify(captured)],{type:'application/json'}));};
$('pp-replay').onclick=()=>$('pp-file').click();
$('pp-file').onchange=async()=>{
  try{
    const file=$('pp-file').files[0];if(!file)return;if(file.size>6*1024*1024)throw Error('recording too large');
    const data=JSON.parse(await file.text());if(data.schema!=='pocket-motion-v1'||!Array.isArray(data.frames)||!data.frames.length||data.frames.at(-1).ms>600000)throw Error('recording schema');
    // Validate all samples and monotonic replay timestamps before switching.
    if(data.frames.some(f=>!Number.isFinite(f.ms)||f.ms<0||!f.sample||Math.abs(f.sample.roll)>180||Math.abs(f.sample.pitch)>180||Math.abs(f.sample.yawRate)>4000))throw Error('invalid motion recording');
    replayMotion(data.frames,data.mapping,data.neutral);
    release();mode='replay';resetInput();mapper=new MotionMapper(data.mapping);mapper.center(data.neutral);
    replay={frames:data.frames,index:0,start:performance.now()};updateMode();status('Motion replay running · no device');
  }catch(e){status('Replay: '+e.message);}finally{$('pp-file').value='';}
};
for(const [id,slider] of [['pp-roll',roll],['pp-pitch',pitch],['pp-twist',twist]])slider.oninput=()=>{$(id+'-o').textContent=slider.value+'°'+(slider===twist?'/s':'');};
function frame(now){
  const key=[preset.composition,preset.intensity,preset.scale].join('/');
  if(key!==applied&&plasma()?.composition(preset.composition,preset.intensity,preset.scale))applied=key;
  if(mode==='sim'&&now-lastSim>=33){
    lastSim=now;onSample({roll:Number(roll.value),pitch:Number(pitch.value),yawRate:Number(twist.value),boot:false,touch:0,shake:false},now);
    $('pp-info').textContent='X '+lastMotion.x.toFixed(2)+' · Y '+lastMotion.y.toFixed(2)+' · Twist '+lastMotion.twist.toFixed(2);
  }
  if(mode==='replay'&&replay){
    const elapsed=now-replay.start;
    let budget=120;
    while(budget--&&replay.index<replay.frames.length&&replay.frames[replay.index].ms<=elapsed){
      const item=replay.frames[replay.index++];onSample(item.sample,replay.start+item.ms);
    }
    if(replay.index===replay.frames.length){simulate();status('Replay complete');}
  }
  if((mode==='usb'||mode==='bridge')&&(!hasSample||now-lastSample>750)){
    if(!stale){stale=true;move(mapper.idle());device?.clearPending?.();status('IMU stale: neutral; LED watchdog engaged');}
  }
  if(!recording.active&&$('pp-record').textContent==='Stop recording'){captured=recording.stop();$('pp-record').textContent='Record';$('pp-export').disabled=false;}
  if(now-lastLed>=100){
    lastLed=now;
    const {rgb,source}=matrixFrame(preset.led,lastMotion,now/700,plasma()?.sampleLed?.(),stale);
    ledSource=source;
    lastRgb=smoothRgb(lastRgb,rgb);paintPreview($('pp-led'),lastRgb);
    $('pp-led-source').textContent=source+(stale?' · device output inhibited':'');
    if(device&&hasSample&&!stale)device.sendLed(dimRgb(lastRgb),seq++&65535);
  }
  requestAnimationFrame(frame);
}
syncControls();updateMode();window.__pocketDiagnostics=()=>({mode,stale,count,ledSource,composition:preset.composition,plasmaReady:Boolean(plasma()?.ready),motion:{...lastMotion}});
window.addEventListener('pagehide',()=>release());
requestAnimationFrame(frame);
