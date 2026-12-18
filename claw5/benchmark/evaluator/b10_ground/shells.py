"""Sensitivity check including eight USB shield slots as grounded transitions."""
import sys
from access import HOME, access,save


if __name__=='__main__':
    dest=HOME/sys.argv[1]
    for name in sys.argv[2:]:
        f = HOME/'ground01'/name if name in ('V0','V1') else dest/name
        info = access(f,propose=name=='V1',include_shells=True)
        save(dest/(name+'-slots.json'),info)
        print(name,'main plane p90 / worst',info['main_plane']['p90'],info['main_plane']['worst'],flush=True)
        print(name,'first transition',info['median'],info['p90'],info['worst'],info['over5'],flush=True)
        print([p['xy'] for p in info.get('proposals',[])],flush=True)
