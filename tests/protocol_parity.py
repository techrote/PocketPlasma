"""Optional deterministic JavaScript/Python telemetry comparison; no browser or device.

Run: python tests/protocol_parity.py [--output build/protocol-parity.json]
The fixed 59-case corpus is generated in memory, not stored as large byte dumps.
This standalone check is deliberately outside unittest and Node test discovery.
"""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.serial_bridge import TelemetryDecoder


def line(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode('utf-8') + b'\n'


def imu(seq=1, **overrides):
    return dict(v=1, type='imu', seq=seq, ms=seq, pitch=-20, roll=10, yawRate=50,
                shake=False, touch=0, boot=False) | overrides


def corpus():
    hello = line(dict(v=1, type='hello', device='PocketPlasma-S3', leds=64))
    bom, cases = b'\xef\xbb\xbf', []

    def add(name, *chunks):
        cases.append({'name': name, 'chunks': [base64.b64encode(chunk).decode() for chunk in chunks]})

    add('plain_hello_and_imu', hello + line(imu()))
    add('leading_bom_hello', bom + hello)
    add('leading_bom_imu_then_good', bom + line(imu(1)) + line(imu(2)))
    for at in (1, 2, 3):
        wire = bom + hello + line(imu())
        add(f'split_bom_{at}', wire[:at], wire[at:])
    add('bom_hello_cannot_reset_sequence', line(imu(500)), bom + hello + line(imu(1)), hello + line(imu(0)))
    add('bom_after_whitespace', b' ' + bom + hello + line(imu()))
    add('bom_inside_ignored_string', line(imu(note='a\ufeffb')))
    add('crlf', hello[:-1] + b'\r\n' + line(imu())[:-1] + b'\r\n')
    for size in (511, 512, 513):
        body = line(imu())[:-1]
        add(f'line_{size}_bytes', body + b' ' * (size-len(body)) + b'\n' + line(imu(2)))
        add(f'crlf_{size}_bytes_including_cr', body + b' ' * (size-len(body)-1) + b'\r\n' + line(imu(2)))
    for name, bad in [('continuation', b'\x80'), ('overlong', b'\xc0\xaf'),
                      ('surrogate', b'\xed\xa0\x80'), ('out_of_range', b'\xf4\x90\x80\x80'),
                      ('incomplete', b'\xe2\x82')]:
        add('bad_utf8_' + name, bad + b'\n' + line(imu()))
    utf8 = line(imu(note='aé☀'))
    for at in (utf8.index(b'\xc3')+1, utf8.index(b'\xe2')+1, utf8.index(b'\xe2')+2):
        add(f'split_valid_utf8_{at}', utf8[:at], utf8[at:])
    for size in (8192, 8193):
        tail = line(imu())
        add(f'chunk_{size}_ends_newline', b'x' * (size-len(tail)-1) + b'\n' + tail, line(imu(2)))
        add(f'chunk_{size}_unterminated', b'x' * size, line(imu(1)), line(imu(2)))
    add('overflow_chunk_clears_pending', b'{', b'x' * 8193, b'\n', line(imu()))
    add('all_numeric_limits', line(imu(0, ms=0, pitch=-180, roll=180, yawRate=-4000, touch=3, boot=True, shake=True)),
        line(imu(32767, ms=4294967295, pitch=180, roll=-180, yawRate=4000, touch=0)))
    for key in ('v', 'seq', 'ms', 'touch', 'pitch', 'roll', 'yawRate'):
        add('numeric_bool_' + key, line(imu() | {key: True}))
    for key, value in [('v', 2), ('seq', -1), ('seq', 65536), ('seq', 1.5), ('ms', -1), ('ms', 4294967296),
                       ('touch', -1), ('touch', 4), ('boot', 0), ('shake', 1), ('pitch', 180.0001),
                       ('roll', -180.0001), ('yawRate', 4000.0001), ('roll', '10')]:
        add(f'invalid_{key}_{value}', line(imu() | {key: value}))
    add('integral_float_fields', line(imu(1.0, v=1.0, ms=2.0, touch=3.0)))
    add('negative_zero', line(imu(0, pitch=-0.0, roll=0.0, yawRate=-0.0)))
    for token in ('NaN', 'Infinity', '-Infinity', '1e400'):
        add('numeric_token_' + token, line(imu()).replace(b'"roll":10', b'"roll":' + token.encode()))
    add('duplicate_key_last_wins', line(imu()).replace(b'"roll":10', b'"roll":999,"roll":10'))
    add('batch_delivery_cap', hello + b''.join(line(imu(seq)) for seq in range(66)))
    return cases


NODE_RUNNER = """import fs from 'node:fs';
import {TelemetryDecoder} from './web/pocket/protocol.mjs';
const cases=JSON.parse(fs.readFileSync(0,'utf8'));
console.log(JSON.stringify({version:process.version,results:cases.map(item=>{
  const d=new TelemetryDecoder();
  return item.chunks.map(chunk=>{
    const frames=d.push(Buffer.from(chunk,'base64'));
    return {frames,accepted:d.accepted,invalid:d.invalid,stale:d.stale,
      sequence:d.seq,pending:d.length,discard:d.discard};
  });
})}));"""


def browser_delivery(frames):
    """Apply the documented delivery policy to Python's validated records."""
    hellos = [index for index, frame in enumerate(frames) if frame['type'] == 'hello']
    if hellos:
        following = frames[hellos[-1]:]
        return following[:1] + following[1:][-63:]
    return frames[-64:]


def compare(node='node'):
    cases = corpus()
    process = subprocess.run([node, '--input-type=module', '-e', NODE_RUNNER], cwd=ROOT,
                             input=json.dumps(cases), capture_output=True, text=True,
                             timeout=15, check=True)
    javascript = json.loads(process.stdout)
    if len(javascript['results']) != len(cases):
        raise ValueError('JavaScript runner returned an incomplete comparison')
    results = []
    for case, actual_steps in zip(cases, javascript['results']):
        decoder, accepted, differences, coalesced = TelemetryDecoder(), 0, [], False
        if len(actual_steps) != len(case['chunks']):
            raise ValueError('JavaScript runner omitted an input chunk')
        for index, (chunk, actual) in enumerate(zip(case['chunks'], actual_steps)):
            frames = decoder.feed(base64.b64decode(chunk))
            accepted += len(frames)
            expected = dict(frames=browser_delivery(frames), accepted=accepted,
                            invalid=decoder.invalid, stale=decoder.stale,
                            sequence=decoder.sequence, pending=len(decoder.pending), discard=decoder.discard)
            coalesced |= expected['frames'] != frames
            if actual != expected:
                differences.append({'chunk': index, 'javascript': actual, 'expected_from_python': expected})
        results.append({'name': case['name'], 'passed': not differences,
                        'validated_records': accepted, 'invalid': decoder.invalid, 'stale': decoder.stale,
                        'browser_delivery_coalesced': coalesced, **({'differences': differences} if differences else {})})
    source_files = ('web/pocket/protocol.mjs', 'tools/serial_bridge.py', 'tests/protocol_parity.py')
    return {'schema': 'pocket-protocol-parity-v1', 'python': sys.version.split()[0], 'node': javascript['version'],
            'source_sha256': {name: hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in source_files},
            'case_count': len(results), 'passed': all(item['passed'] for item in results),
            'delivery_policy': 'Browser retains the latest Hello and newest following IMUs within 64 records; Python feeds its separate slot.',
            'cases': results}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--node', default='node', help='Node.js executable (default: node)')
    cli.add_argument('--output', type=Path, help='Optional compact JSON comparison report')
    args = cli.parse_args()
    try:
        report = compare(args.node)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        cli.exit(1, f'Protocol comparison could not run: {error}\n')
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2, sort_keys=True)+'\n', encoding='utf-8')
    if report['passed']:
        coalesced = sum(item['browser_delivery_coalesced'] for item in report['cases'])
        print(f"PASS: {report['case_count']} protocol cases; {coalesced} exercises the documented delivery policy.")
    else:
        print(json.dumps([case for case in report['cases'] if not case['passed']], indent=2))
        raise SystemExit(1)


if __name__ == '__main__':
    main()
