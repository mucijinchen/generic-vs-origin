import hashlib, time, urllib.request
from pathlib import Path
for name in ['index.html','drug.html','tools.html']:
    expected=Path(name).read_bytes()
    for attempt in range(15):
        try:
            with urllib.request.urlopen('https://mucijinchen.github.io/generic-vs-origin/'+name+'?v='+hashlib.sha256(expected).hexdigest()[:12],timeout=12) as response:
                if response.status==200 and response.read()==expected:
                    print(name,200,'identical',flush=True)
                    break
        except OSError as e:
            print(e)
        time.sleep(10)
    else: raise SystemExit('Pages mismatch: '+name)
