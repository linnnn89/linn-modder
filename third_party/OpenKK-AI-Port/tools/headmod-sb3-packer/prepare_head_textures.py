"""Deterministic UV-aware preparation; explicit per-character recipe, never edits input.

Requires Python + NumPy + Pillow. Color compensation uses the existing PS_to_KK_Color.cmd.
No inference that a diffuse image can uniquely determine a semantic DetailMask.
"""
import argparse, json, subprocess
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFilter


def triangles(obj, size):
    """Yield covered UV pixel centres and barycentric weights (top-down PNG rows)."""
    for tri in obj['triangles']:
        uv=np.array(tri['uv'],float)*size
        uv[:,1]=size-uv[:,1]
        lo=np.maximum(np.floor(uv.min(0)).astype(int),0)
        hi=np.minimum(np.ceil(uv.max(0)).astype(int),size-1)
        if np.any(hi<lo): continue
        xx,yy=np.meshgrid(np.arange(lo[0],hi[0]+1)+.5,np.arange(lo[1],hi[1]+1)+.5)
        a,b,c=uv
        den=(b[1]-c[1])*(a[0]-c[0])+(c[0]-b[0])*(a[1]-c[1])
        if abs(den)<1e-10: continue
        w0=((b[1]-c[1])*(xx-c[0])+(c[0]-b[0])*(yy-c[1]))/den
        w1=((c[1]-a[1])*(xx-c[0])+(a[0]-c[0])*(yy-c[1]))/den
        w2=1-w0-w1
        keep=(w0>=-1e-7)&(w1>=-1e-7)&(w2>=-1e-7)
        yield tri,xx[keep].astype(int),yy[keep].astype(int),np.stack([w0[keep],w1[keep],w2[keep]],1)


def grow(mask, pixels):
    return np.asarray(Image.fromarray(mask.astype('uint8')*255).filter(ImageFilter.MaxFilter(pixels*2+1)))>0


def lut(cmd, source, dest):
    subprocess.run(['cmd.exe','/d','/c',str(cmd),str(source),str(dest)],check=True)


def inpaint(image, mask):
    """Harmonic RGB fill from the boundary; alpha and unmasked pixels stay exact."""
    out=image.copy()
    yy,xx=np.where(mask)
    if not len(xx):
        return out, {'iterations':0,'last_residual_8bit':0.,'bbox':None}
    x0,x1=max(0,xx.min()-2),min(mask.shape[1],xx.max()+3)
    y0,y1=max(0,yy.min()-2),min(mask.shape[0],yy.max()+3)
    m=mask[y0:y1,x0:x1]
    a=out[y0:y1,x0:x1,:3].astype(float)
    boundary=grow(m,1)&~m
    a[m]=np.median(a[boundary],axis=0)
    # Jacobi is deterministic; only the explicitly masked pixels are written.
    residual=0.
    for step in range(5000):
        avg=(np.roll(a,1,0)+np.roll(a,-1,0)+np.roll(a,1,1)+np.roll(a,-1,1))*.25
        residual=float(np.max(np.abs(avg[m]-a[m])))
        a[m]=avg[m]
        if residual<.002: break
    block=out[y0:y1,x0:x1,:3]
    block[m]=np.rint(a[m]).clip(0,255).astype('uint8')
    return out, {'iterations':step+1,'last_residual_8bit':residual,'bbox':[int(x0),int(y0),int(x1),int(y1)]}


def main():
    ap=argparse.ArgumentParser();ap.add_argument('recipe');args=ap.parse_args()
    recipe_path=Path(args.recipe).resolve()
    cfg=json.loads(recipe_path.read_text(encoding='utf-8-sig'))
    for field in ['source','geometry','output_directory','lut_cmd']:
        if cfg.get(field):
            p=Path(cfg[field])
            cfg[field]=str(p if p.is_absolute() else (recipe_path.parent/p).resolve())
    color_mode=cfg.get('color_transform','ps_to_kk')
    if color_mode not in ['ps_to_kk','none']:raise ValueError('Unknown color_transform')
    skin_objects=cfg.get('skin_objects',['Face'])
    skin_materials=cfg.get('skin_materials',['faceA'])
    special_materials=cfg.get('special_materials',['special'])
    axes=cfg.get('feature_axes',[0,2,1])
    if sorted(axes)!=[0,1,2]:raise ValueError('feature_axes must permute X/Y/Z indices 0,1,2')
    comparison=cfg.get('front_comparison','less')
    if comparison not in ['less','greater']:raise ValueError('Unknown front_comparison')
    character=cfg['character']
    if not character or any(c in character for c in '/\\:\"\r\n') or character in ['.','..']:
        raise ValueError('character must be a filename prefix')
    out=Path(cfg['output_directory'])
    if out.exists(): raise FileExistsError('Use a new output directory: '+str(out))
    out.mkdir(parents=True)
    source=Image.open(cfg['source']).convert('RGBA')
    src=np.array(source)
    size=source.width
    if source.size!=(size,size):raise ValueError('This UV rasterizer expects a square atlas')
    geometry=json.loads(Path(cfg['geometry']).read_text(encoding='utf-8-sig'))
    if not set(skin_objects)<=set(geometry['objects']):raise ValueError('Configured skin object missing in geometry')
    used=np.zeros((size,size),bool)
    feature=np.zeros((size,size),np.float32)
    skin=np.zeros((size,size),bool)
    for name,obj in geometry['objects'].items():
        xyz=np.array(obj['world'])
        for tri,x,y,w in triangles(obj,size):
            used[y,x]=True
            if name not in skin_objects or tri['material'] not in skin_materials+special_materials:continue
            skin[y,x]=True
            # Both mirrored UV contributions use MAX, not last-face-wins.
            p=w @ xyz[tri['vertices']]
            strength=np.zeros(len(x),float)
            for e in cfg['features']:
                radial=((p[:,axes[0]]-e['x'])/e['rx'])**2+((p[:,axes[1]]-e['z'])/e['rz'])**2
                s=np.clip((1.02-radial)/.04,0,1)
                s*=p[:,axes[2]]<e['front_y_max'] if comparison=='less' else p[:,axes[2]]>e['front_y_max']
                strength=np.maximum(strength,s)
            for cut in cfg.get('feature_cutouts',[]):
                radial=((p[:,axes[0]]-cut['x'])/cut['rx'])**2+((p[:,axes[1]]-cut['z'])/cut['rz'])**2
                strength*=1-np.clip((1.02-radial)/.04,0,1)
            if tri['material'] in special_materials:
                # The entire already-approved special foundation is an eye cover.
                strength[:]=1
            feature[y,x]=np.maximum(feature[y,x],strength)
    padded=grow(used,cfg['uv_padding_pixels'])
    clean_roi=Image.new('L',(size,size))
    dr=ImageDraw.Draw(clean_roi)
    for box in cfg['accessory_rectangles_xy']:
        dr.rectangle(tuple(int(v*size) for v in box),fill=255)
    clean=(np.asarray(clean_roi)>0)&~padded
    face_src=src.copy();face_src[clean,:3]=cfg['unused_fill_rgb']
    Image.fromarray(face_src).save(out/'face_clean_source.png')
    Image.fromarray(clean.astype('uint8')*255).save(out/'accessory_cleanup_mask.png')
    Image.fromarray(padded.astype('uint8')*255).save(out/'protected_uv_mask.png')
    face_path=out/(character+'_face.png')
    if color_mode=='ps_to_kk':
        lut(Path(cfg['lut_cmd']),out/'face_clean_source.png',face_path)
    else:
        Image.fromarray(face_src).save(face_path)
    face=np.array(Image.open(face_path).convert('RGBA'))
    assert np.array_equal(face[...,3],src[...,3]),'LUT changed alpha'
    # Color test restricted to the exact lower-eye part of the skin UV island.
    erase=np.zeros((size,size),bool)
    if cfg.get('special_cleanup_enabled',True):
        roi=Image.new('L',(size,size));dr=ImageDraw.Draw(roi)
        dr.polygon([(round(x*size),round(y*size)) for x,y in cfg['lower_line_polygon_xy']],fill=255)
        red=(src[...,0].astype(float)-src[...,1])>cfg['lower_line_red_minus_green']
        dark=src[...,1]<cfg['lower_line_green_max']
        erase=grow((np.array(roi)>0)&red&dark,cfg['lower_line_padding_pixels'])&(np.array(roi)>0)
    special,fill_info=inpaint(face,erase)
    assert np.array_equal(special[~erase],face[~erase])
    assert np.array_equal(special[...,3],face[...,3])
    Image.fromarray(special).save(out/(character+'_special.png'))
    Image.fromarray(erase.astype('uint8')*255).save(out/'special_edit_mask.png')
    # Extend UV borders slightly without turning the rest of the face bright.
    f=Image.fromarray(np.rint(feature*255).astype('uint8')).filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.GaussianBlur(1))
    feature=np.array(f).astype(float)/255
    b0,b1=cfg['detail_blue_base'],cfg['detail_blue_features']
    dm=np.zeros_like(src);dm[...,3]=255;dm[...,2]=np.rint(b0+(b1-b0)*feature).astype('uint8')
    Image.fromarray(dm).save(out/(character+'_dm.png'))
    clown=np.ones_like(src)*255;clown[...,:2]=np.rint(255*(1-feature[...,None])).astype('uint8');clown[...,2]=255
    Image.fromarray(clown).save(out/(character+'_clown_uv.png'))
    report={'status':'PREPARED_HEAD_TEXTURES_V001','source':cfg['source'],'recipe':str(recipe_path),'size':list(source.size),
      'color_transform':color_mode,'skin_objects':skin_objects,'skin_materials':skin_materials,'special_materials':special_materials,
      'accessory_pixels_cleared':int(clean.sum()),'used_or_padding_pixels_changed':int((clean&padded).sum()),
      'lower_line_mask_pixels':int(erase.sum()),'special_changed_pixels':int(np.any(face!=special,axis=2).sum()),
      'special_outside_mask_difference':int(np.any(face[~erase]!=special[~erase],axis=1).sum()),
      'alpha_preserved':True,'inpaint':fill_info,'detail_palette':{'base':[0,0,b0],'feature':[0,0,b1]},
      'detail_rg_nonzero':int(np.count_nonzero(dm[...,:2])),
      'detail_high_pixels':int((dm[...,2]>=250).sum()),
      'note':'Semantic candidate from measured tutorial palette and this character geometry; not a reverse-engineered game shader.'}
    (out/'texture-report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2))

if __name__=='__main__':main()
