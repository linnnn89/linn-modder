import struct,numpy as np
from pathlib import Path
def read_mesh(path):
 f=Path(path).open('rb')
 def i():return struct.unpack('<i',f.read(4))[0]
 def fl():return struct.unpack('<f',f.read(4))[0]
 def arr(cols=3,typ='<f4'):
  n=i();return np.frombuffer(f.read(n*cols*4),dtype=typ).copy().reshape(n,cols)
 def string():
  n=0;shift=0
  while True:
   v=f.read(1)[0];n|=(v&127)<<shift
   if v<128:break
   shift+=7
  return f.read(n).decode('utf8')
 assert i()==0x48454144 and i()==1
 d={k:arr() for k in ['vertices','normals','bakedVertices','bakedNormals']};d['tangents']=arr(4);d['uv']=[arr(4) for _ in range(4)];d['colors']=arr(4);d['triangles']=[arr(1,'<i4').ravel() for _ in range(i())]
 n=i();d['weightIndices']=np.zeros((n,4),np.int32);d['weights']=np.zeros((n,4),np.float32)
 for v in range(n):d['weightIndices'][v]=np.frombuffer(f.read(16),'<i4');d['weights'][v]=np.frombuffer(f.read(16),'<f4')
 d['bindposes']=arr(16).reshape(-1,4,4);d['shapes']=[]
 for _ in range(i()):
  name=string();frames=[]
  for _ in range(i()):frames.append(dict(weight=fl(),positions=arr(),normals=arr(),tangents=arr()))
  d['shapes'].append(dict(name=name,frames=frames))
 assert not f.read();f.close();return d

import numpy as np
def skin_matrix(snapshot,record,data):
    bones={b['path']:np.array(b['toHead']).reshape(4,4) for b in snapshot['bones']}
    mats=np.stack([bones[b]@data['bindposes'][i] for i,b in enumerate(record['bones'])])
    return (mats[data['weightIndices']]*data['weights'][:,:,None,None]).sum(1)
