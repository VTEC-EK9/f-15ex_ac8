"""Convert WT packed surface channels for standard Blender materials."""
import math
from pathlib import Path
import numpy as np
from PIL import Image
from .wt_source import digest

def packed_maps(source, output, slopes):
    """Decode A/G normals, inverted R roughness, B metal without invented AO."""
    source=Path(source);output=Path(output);output.mkdir(parents=True,exist_ok=True)
    tag=digest(source)[:20]+('_NO' if slopes else '_N')
    npath=output/(tag+'.png');mpath=output/(tag+'_MRX.png')
    with Image.open(source) as image:packed=np.asarray(image.convert('RGBA'))
    height,width=packed.shape[:2];normal=np.empty((height,width,3),dtype=np.uint8)
    intensity=2.3;cap=intensity/math.sqrt(1+intensity**2) if slopes else 1.
    clipped=0
    for y in range(0,height,128):
        row=packed[y:y+128];xy=np.stack((row[...,3],row[...,1]),-1).astype(float)/127.5-1
        length=np.linalg.norm(xy,axis=-1);clipped+=int((length>cap).sum())
        xy*=np.minimum(1,cap/np.maximum(length,1e-12))[...,None]
        z=np.sqrt(np.maximum(1-(xy*xy).sum(-1),1e-12))
        if slopes:
            normal[y:y+128,:,:2]=np.rint((xy/z[...,None]/intensity+1)*127.5).clip(0,255).astype(np.uint8)
            normal[y:y+128,:,2]=255
        else:normal[y:y+128]=np.rint((np.dstack((xy,z))+1)*127.5).clip(0,255).astype(np.uint8)
    mrx=np.empty_like(packed);mrx[...,0]=packed[...,2];mrx[...,1]=255-packed[...,0];mrx[...,2:]=255
    Image.fromarray(normal).save(npath);Image.fromarray(mrx).save(mpath)
    return dict(normal=npath,masks=mpath,dimensions=[width,height],bounded_pixels=clipped)
