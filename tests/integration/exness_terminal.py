"""PTY checks with a disposable local signing key. No network, no credential files."""
import os
import pty
import select
import subprocess
import time
import termios
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / 'scripts' / 'kiem-tra-exness.sh'
secret = subprocess.check_output(['node', '-e', """
const {privateKey}=require('node:crypto').generateKeyPairSync('ed25519');
const {d,x}=privateKey.export({format:'jwk'});
process.stdout.write(Buffer.concat([Buffer.from(d,'base64url'),Buffer.from(x,'base64url')]).toString('hex'));
"""])
assert len(secret) == 128

def trial(answers, expected):
    master, slave = pty.openpty()
    out = b''
    env = dict(os.environ, NODE_DEBUG='https')
    try:
        with subprocess.Popen(['/bin/bash', str(SCRIPT)], cwd=ROOT, stdin=slave,
                              stdout=slave, stderr=slave, env=env) as proc:
            def wait_for(needle):
                nonlocal out
                until = time.monotonic()+5
                while needle.encode() not in out:
                    if time.monotonic() > until or not select.select([master],[],[],1)[0]:
                        if proc.poll() is not None or time.monotonic()>until:
                            raise AssertionError('Missing prompt or result: '+needle)
                        continue
                    out += os.read(master,4096)
            try:
                for label, value in answers:
                    wait_for(label)
                    assert not termios.tcgetattr(slave)[3] & termios.ECHO
                    os.write(master,value+b'\r')
                wait_for('TRACE_EXNESS='+expected)
                assert proc.wait(timeout=3)==(0 if expected=='LOCAL_OK' else 1)
                assert termios.tcgetattr(slave)[3] & termios.ECHO
                assert secret[:16] not in out and b'bad-sentinel' not in out
                if expected.startswith('STOP_'):
                    assert 'Khóa riêng'.encode() not in out
            finally:
                if proc.poll() is None:
                    proc.kill()
    finally:
        os.close(master)
        os.close(slave)
    print('PASS',expected)

first = [('Chọn 1 hoặc 2',b''),('gõ DEMO',b'DEMO')]
second = [('Chọn 1 hoặc 2',b'2'),('gõ DEMO',b'DEMO')]
trial(first+[('Khóa riêng',secret)],'LOCAL_OK')
trial(first+[('Khóa riêng',b'bad-sentinel')],'KEY_REVIEW')
trial(first+[('Khóa riêng',b'\x03')],'CANCELLED')
trial(second[:1]+[('gõ DEMO',b'MIXED')],'STOP_SCOPE')
trial(second+[('gõ FREE',b'')],'STOP_CONFIRM')
trial(second+[('gõ FREE',b'FREE'),('gõ XAUUSD',b'XAUUSDm')],'STOP_CONFIRM')
trial(second+[('gõ FREE',b'FREE'),('gõ XAUUSD',b'XAUUSD'),('Số tài khoản',b'invalid'),
              ('Khóa API của',b'bad-sentinel'),('Khóa riêng',secret)],'INPUT_REVIEW')
assert subprocess.run(['/bin/bash', str(SCRIPT)], stdin=subprocess.DEVNULL,
                      stdout=subprocess.PIPE, check=False).returncode==2
print('PASS TERMINAL_ONLY')
