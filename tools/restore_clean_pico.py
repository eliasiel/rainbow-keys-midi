"""Restore a verified pre-nuke backup's assets and fresh local application files."""
from pathlib import Path
import ast
import hashlib
import json
import re
import sys
from mpremote.transport_serial import SerialTransport

ROOT = Path(__file__).resolve().parents[1]
BACKUP = ROOT / 'backups/pre_nuke_20261122'
STAGE = BACKUP / 'restore'


def prepare():
    saved = json.loads((BACKUP / 'manifest.json').read_text())
    for remote, entry in saved.items():
        data = (BACKUP / 'files' / remote.lstrip('/')).read_bytes()
        assert hashlib.sha256(data).hexdigest() == entry['sha256'], remote
    sources = {}
    upload_script = (ROOT / 'upload_to_pico.ps1').read_text(encoding='utf-8-sig')
    deploy_block = upload_script.split('$Files = @(', 1)[1].split(')', 1)[0]
    for name in re.findall(r'"([^"]+\.py)"', deploy_block) + ['toy_song_anim.py']:
        sources[name] = ROOT / 'src' / name
    for path in (ROOT / 'src/anims').iterdir():
        if path.is_file() and path.suffix in ('.py', '.olbm'):
            sources['anims/' + path.name] = path
    for name in ('startup_rgb.py', 'rainbow_keys_intro.sev', 'rainbow_keys_intro.olbm'):
        sources[name] = ROOT / 'assets/intro' / name
    # Preserve the installed song selection and the animation preference.
    for remote in saved:
        name = remote.lstrip('/')
        if name.startswith('songs/'):
            local = ROOT / 'assets' / name
            sources[name] = local if local.is_file() else BACKUP / 'files' / name
        elif name == 'disable_song_animation':
            sources[name] = BACKUP / 'files' / name
    manifest = {}
    for name, source in sources.items():
        data = source.read_bytes()
        if source.suffix == '.py':
            ast.parse(data.decode('utf-8-sig'), filename=str(source))
        target = STAGE / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        manifest[name] = {'size': len(data), 'sha256': hashlib.sha256(data).hexdigest(),
                          'source': str(source)}
    (BACKUP / 'restore_manifest.json').write_text(json.dumps(manifest, indent=2))
    print('STAGED', len(manifest), 'files;', sum(x['size'] for x in manifest.values()), 'bytes')


def restore(port):
    manifest = json.loads((BACKUP / 'restore_manifest.json').read_text())
    t = SerialTransport(port, baudrate=115200)
    try:
        t.enter_raw_repl(soft_reset=True)
        # Clean MicroPython has no application watchdog; no main.py until last.
        t.exec("import os, hashlib, binascii\ndef filehash(path):\n h=hashlib.sha256()\n with open(path,'rb') as f:\n  while True:\n   b=f.read(4096)\n   if not b: break\n   h.update(b)\n return binascii.hexlify(h.digest()).decode()")
        for directory in ('anims', 'songs'):
            t.exec("try:\n os.mkdir(%r)\nexcept OSError:\n pass" % directory)
        names = sorted(manifest, key=lambda name: (name == 'main.py', name))
        verified = {}
        for index, name in enumerate(names, 1):
            data = (STAGE / name).read_bytes()
            assert hashlib.sha256(data).hexdigest() == manifest[name]['sha256']
            # A rerun safely resumes previously verified uploads.
            try:
                current = t.eval('filehash(%r)' % ('/' + name))
            except Exception:
                current = None
            if current != manifest[name]['sha256']:
                temporary = '/' + name + '.upload'
                t.fs_writefile(temporary, data, chunk_size=1024)
                actual = t.eval('filehash(%r)' % temporary)
                assert actual == manifest[name]['sha256'], name
                t.exec('os.rename(%r,%r)' % (temporary, '/' + name))
            verified[name] = manifest[name]['sha256']
            print('VERIFIED %d/%d %s' % (index, len(names), name), flush=True)
        (BACKUP / 'upload_verified.json').write_text(json.dumps(verified, indent=2))
        print('ALL FILES VERIFIED; resetting', flush=True)
        # Avoid raw-paste waiting for a final acknowledgement across USB reset.
        t.use_raw_paste = False
        t.exec_raw_no_follow('import machine; machine.reset()')
    finally:
        t.close()


if __name__ == '__main__':
    if sys.argv[1] == 'prepare':
        prepare()
    elif sys.argv[1] == 'restore':
        restore(sys.argv[2] if len(sys.argv) > 2 else 'COM3')
    else:
        raise SystemExit('Use prepare or restore [COM3]')
