"""Derive a two-layer ground map from the verified export, without labels."""
from planes import *
import tempfile
folder,out=Path(sys.argv[1]),Path(sys.argv[2])
tempfile.tempdir=str(out)
data=copper(folder)
earth=data[-1]
xx=np.arange(0,100,.05)[None,:]
yy=np.arange(60,0,-.05)[:,None]
for g in earth: sh.prepare(g)
mask=sum((2**i)*sh.contains_xy(g,xx,yy).astype('uint8') for i,g in enumerate(earth))
pal=['101e30','384252','244661','396163']
Image.fromarray(np.array([list(bytes.fromhex(s)) for s in pal],dtype=np.uint8)[mask]).save(out/'plane.png')
