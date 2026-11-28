import sys, time, numpy as np, trimesh
from PIL import Image
sys.path.insert(0, "backend")
from app.fidelity import SF3D_CAMERA as cam
glb, photo, out = sys.argv[1:4]
t0=time.time()
mesh = trimesh.load_scene(glb, file_type="glb", process=False).to_mesh()
uv = mesh.visual.uv; tex = np.asarray(mesh.visual.material.baseColorTexture.convert("RGB")).astype(np.float32)/255
T = tex.shape[0]
ph = np.asarray(Image.open(photo).convert("RGBA")).astype(np.float32)/255; P = ph.shape[0]
pos = np.array(cam.position); fwd = -pos/np.linalg.norm(pos); right = np.cross(fwd, cam.up); right/=np.linalg.norm(right); up=np.cross(right,fwd)
f = (P/2)/np.tan(np.radians(cam.fov_deg/2))
def to_img(p):
    r = p-pos; d = r@fwd
    return np.stack([P/2+f*(r@right)/d, P/2-f*(r@up)/d, d], -1)
V = to_img(mesh.vertices); F = mesh.faces
# z-buffer
Z = np.full((P,P), np.inf)
for tri in F:
    a,b,c = V[tri]; x0,x1 = int(max(0,np.floor(min(a[0],b[0],c[0])))), int(min(P-1,np.ceil(max(a[0],b[0],c[0]))))
    y0,y1 = int(max(0,np.floor(min(a[1],b[1],c[1])))), int(min(P-1,np.ceil(max(a[1],b[1],c[1]))))
    if x1<x0 or y1<y0: continue
    xs,ys = np.meshgrid(np.arange(x0,x1+1)+.5, np.arange(y0,y1+1)+.5)
    den = (b[1]-c[1])*(a[0]-c[0])+(c[0]-b[0])*(a[1]-c[1])
    if abs(den)<1e-12: continue
    l1=((b[1]-c[1])*(xs-c[0])+(c[0]-b[0])*(ys-c[1]))/den; l2=((c[1]-a[1])*(xs-c[0])+(a[0]-c[0])*(ys-c[1]))/den; l3=1-l1-l2
    m=(l1>=-1e-4)&(l2>=-1e-4)&(l3>=-1e-4)
    if not m.any(): continue
    z=l1*a[2]+l2*b[2]+l3*c[2]; Y=ys[m].astype(int); X=xs[m].astype(int)
    np.minimum.at(Z,(Y,X),z[m])
# UV raster
U = np.stack([uv[:,0]*T, (1-uv[:,1])*T],-1)
P3 = np.zeros((T,T,3)); N3=np.zeros((T,T,3)); filled=np.zeros((T,T),bool)
fn = mesh.face_normals
for i,tri in enumerate(F):
    a,b,c = U[tri]; x0,x1 = int(max(0,np.floor(min(a[0],b[0],c[0])))), int(min(T-1,np.ceil(max(a[0],b[0],c[0]))))
    y0,y1 = int(max(0,np.floor(min(a[1],b[1],c[1])))), int(min(T-1,np.ceil(max(a[1],b[1],c[1]))))
    xs,ys = np.meshgrid(np.arange(x0,x1+1)+.5, np.arange(y0,y1+1)+.5)
    den = (b[1]-c[1])*(a[0]-c[0])+(c[0]-b[0])*(a[1]-c[1])
    if abs(den)<1e-12: continue
    l1=((b[1]-c[1])*(xs-c[0])+(c[0]-b[0])*(ys-c[1]))/den; l2=((c[1]-a[1])*(xs-c[0])+(a[0]-c[0])*(ys-c[1]))/den; l3=1-l1-l2
    m=(l1>=-0.02)&(l2>=-0.02)&(l3>=-0.02)
    if not m.any(): continue
    w = mesh.vertices[tri]
    p = l1[m,None]*w[0]+l2[m,None]*w[1]+l3[m,None]*w[2]
    Y=ys[m].astype(int); X=xs[m].astype(int)
    P3[Y,X]=p; N3[Y,X]=fn[i]; filled[Y,X]=True
yy,xx = np.nonzero(filled); p=P3[yy,xx]; n=N3[yy,xx]
q = to_img(p); px=np.clip(q[:,0].astype(int),0,P-1); py=np.clip(q[:,1].astype(int),0,P-1)
view = (pos-p); view/=np.linalg.norm(view,axis=1,keepdims=True); cos=(n*view).sum(1)
vis = (Z[py,px] > q[:,2]-0.01) & (ph[py,px,3]>0.9) & (cos>0.1)
print("texels", filled.sum(), "visible", vis.sum(), f"frac {vis.mean():.2f}", "backfacing frac", (cos<0).mean().round(2))
src = ph[py,px,:3]; gen = tex[yy,xx]
lin = lambda c: np.where(c<=0.04045, c/12.92, ((c+0.055)/1.055)**2.4)
srgb = lambda c: np.where(c<=0.0031308, c*12.92, 1.055*np.clip(c,0,None)**(1/2.4)-0.055)
sel = vis & (cos>0.5)
A = np.c_[lin(gen[sel]), np.ones(sel.sum())]; M,*_ = np.linalg.lstsq(A, lin(src[sel]), rcond=None)
print("affine (linear RGB)\n", M.round(3))
corr = srgb(np.clip(np.c_[lin(gen), np.ones(len(gen))]@M, 0, 1))
w = np.clip((cos-0.1)/0.4,0,1)*vis
new = w[:,None]*src + (1-w[:,None])*corr
outtex = srgb(np.clip(np.c_[lin(tex.reshape(-1,3)), np.ones(T*T)]@M,0,1)).reshape(T,T,3); outtex[yy,xx]=new
Image.fromarray((np.clip(outtex,0,1)*255).astype(np.uint8)).save(out+"-tex.png")
mesh.visual.material.baseColorTexture = Image.fromarray((np.clip(outtex,0,1)*255).astype(np.uint8))
mesh.export(out+".glb")
print("err visible (sRGB 0-255) before", np.abs(gen[sel]-src[sel]).mean()*255, "after-correct-only", np.abs(corr[sel]-src[sel]).mean()*255, "s", round(time.time()-t0,1))
