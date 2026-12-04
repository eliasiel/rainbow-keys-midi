import subprocess,sys,ast,pathlib,hashlib
base=[sys.executable,"-m","mpremote","connect","COM3"]
def remote(code):
    return subprocess.check_output(base+["resume","exec",code],text=True)
names=ast.literal_eval(remote("import os; print(os.listdir('/song_start_backups'))").strip())
dest=pathlib.Path("backups/song_start_originals_20261202")
dest.mkdir(parents=True,exist_ok=True)
for name in names:
    path="/song_start_backups/"+name
    local=dest/name
    subprocess.run(base+["resume","fs","cp",":"+path,str(local)],check=True)
    digest=hashlib.sha256(local.read_bytes()).hexdigest()
    code="""import hashlib,binascii,os
h=hashlib.sha256()
f=open(%r,'rb')
while True:
 b=f.read(1024)
 if not b: break
 h.update(b)
f.close()
assert binascii.hexlify(h.digest()).decode()==%r
os.remove(%r)
print('Archived verified',%r)
"""%(path,digest,path,name)
    print(remote(code),flush=True)
print(remote("import os; os.remove('/songs/Sweet Child Of Mine.sev.volume_tmp') if 'Sweet Child Of Mine.sev.volume_tmp' in os.listdir('/songs') else None; print('Space freed')"))
