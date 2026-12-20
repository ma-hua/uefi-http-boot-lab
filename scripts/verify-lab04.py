import subprocess as sp, time, pathlib, sys
def wait_for(token,timeout=65):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        if log.exists() and token in log.read_bytes(): return
        if p.poll()!=None: break
        time.sleep(.2)
    raise RuntimeError(str(log)+" missing "+str(token))
cases={'current':'LOCAL','outdated':'UPDATE','broken':'STOP','empty':'UNKNOWN'}
for name in sys.argv[1:] or cases:
    want=cases[name]
    with sp.Popen(['bash',str(pathlib.Path(__file__).with_name('vm-lab04.sh')),name],stdin=sp.PIPE,stdout=sp.PIPE, start_new_session=True) as p:
        log=pathlib.Path(p.stdout.readline().decode().strip())/'console.log'
        print(log,flush=True)
        try:
            wait_for(b'End of LAB-04')
            time.sleep(1)
            data=log.read_bytes()
            assert b'grub> ' not in data and data.count(b'DECISION:')==1 and ('DECISION: '+want).encode() in data, data[-800:]
            assert b'Server target: 2.0.0' in data
            if name=='broken': assert b'Installation incomplete' in data
            http=log.with_name('http.log').read_text()
            for f in ['grubx64.efi','grub.cfg','desired.cfg']:
                assert 'GET /'+f+' HTTP/1.1" 200' in http
            print(name,want,flush=True)
        finally:
            try:
                p.communicate(b'\x01x', timeout=10)
            except sp.TimeoutExpired:
                import os, signal
                os.killpg(p.pid, signal.SIGTERM)
                p.wait(timeout=10)
