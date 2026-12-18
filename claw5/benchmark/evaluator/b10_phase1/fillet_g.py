"""Replace two 45-degree corners by a concentric tangent USB quarter-turn.
Add constant-radius transitions on the open stretches of the relay and UART paths.
"""
from math import atan2,cos,sin,hypot,tan,pi,degrees,dist
import shapely as sh


def rounded(lines,vias,pads,width):
    obstacles = []
    def put(n,l,g,r):
        obstacles.append((n,l,g,r))
    for n,l,a,b in lines:
        put(n,l,sh.LineString([a,b]),width[n]*.0127)
    for n,x,y in vias:
        put(n,0,sh.Point(x,y),.3175)
    for part,n,x,y,w,h,th,kind in pads:
        if kind=='ELLIPSE' and abs(w-h)<.001:
            put(n,0 if th else 1,sh.Point(x,y),w/2)
        else:
            put(n,0 if th else 1,sh.box(x-w/2,y-h/2,x+w/2,y+h/2),0)
    def test(n,l,path):
        radius=width[n]*.0127
        return min((path.distance(g)-r-radius for net,layer,g,r in obstacles
                    if net!=n and layer in (0,l)),default=100)
    arcs=[]
    for n,r in [('USB_DP1',3.22),('USB_DN1',3.72)]:
        i,j,k=[m for m,row in enumerate(lines) if row and row[0]==n][-3:]
        cx,cy=38.53,41.53
        start=(cx,cy+r);end=(cx+r,cy)
        curve=sh.LineString([(cx+r*sin(t*pi/360),cy+r*cos(t*pi/360))for t in range(181)])
        other=[v for v in obstacles if not v[0].startswith('USB_D') or not v[0].endswith('1')]
        gap=min(curve.distance(g)-r0-.1016 for _,l,g,r0 in other if l in (0,1))
        print(n,'arc clearance',round(gap,4))
        if gap<.205:raise ValueError('Insufficient pair clearance')
        lines[i]=(n,1,lines[i][2],start);lines[k]=(n,1,end,lines[k][3]);lines[j]=None
        arcs.append((n,1,start,end,-90))
    lines=[r for r in lines if r]
    for i in range(len(lines)-1):
        n,l,a,b=lines[i];net,layer,c,d=lines[i+1]
        if not n.startswith(('USART_','OC')) or (n,l,b)!=(net,layer,c):continue
        u=atan2(b[1]-a[1],b[0]-a[0]);v=atan2(d[1]-b[1],d[0]-b[0])
        turn=(v-u+pi)%(2*pi)-pi
        if abs(abs(turn)-pi/4)>.001:continue
        r=1.3 if n.startswith('OC') else .65
        cut=r*tan(abs(turn)/2)
        if min(dist(a,b),dist(b,d))<cut+.4:continue
        start=(b[0]-cut*cos(u),b[1]-cut*sin(u))
        end=(b[0]+cut*cos(v),b[1]+cut*sin(v))
        signed=r if turn>0 else -r
        curve=sh.LineString([(start[0]+signed*(sin(u+turn*t/64)-sin(u)),
                          start[1]-signed*(cos(u+turn*t/64)-cos(u)))for t in range(65)])
        if test(n,l,curve)<.205:continue
        lines[i]=(n,l,a,start);lines[i+1]=(n,l,end,d)
        arcs.append((n,l,start,end,round(degrees(turn))))
        put(n,l,curve,width[n]*.0127)
    return lines,arcs



