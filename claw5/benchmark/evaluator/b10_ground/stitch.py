"""Apply a bounded set of selected GND vias to the pruned V1 copy."""
import sys
from experiment import HOME, PCB, build, check, sha, load, read, table


def generate(dest,tag,count):
    source = HOME/'ground01/V1'
    if tag=='V4':
        from access import access,save
        data = access(source,propose=True,primary=True)
        save(dest/'V1-primary.json',data)
    else:
        data = load(dest/('V1-slots.json' if tag=='V3' else 'V1-access.json'))
    check(sha(source/'project'/PCB)==data['board'],'stale V1 measurement')
    check(sha(source/'gerber.zip')==data['gerber'],'stale V1 Gerber')
    check(0<count<=len(data['proposals']) and tag.startswith('V'),'bad trial parameters')
    f = build(dest,tag,remove=load(source/'changes.json')['remove'],
              vias=[p['xy'] for p in data['proposals'][:count]])
    for kind in ('LINE','ARC','VIA'):
        old = dict(table(read(source/'project'/PCB),kind))
        new = dict(table(read(f/'trial.epcb2'),kind))
        check(all(new.get(k)==b for k,b in old.items()),'existing routing changed')
        check(len(new)==len(old)+(count if kind=='VIA' else 0),'unexpected edit')
    check(load(f/'trial.json')['geometry']=='PASS','trial geometric failure')


if __name__=='__main__':
    generate(HOME/sys.argv[1],sys.argv[2],int(sys.argv[3]))
