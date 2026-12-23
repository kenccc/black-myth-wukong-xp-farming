import sys,time,cv2
sys.path.insert(0,'.')
from bot import eyes
import glob
last=None; T=0; n=0
for p in sorted(glob.glob(sys.argv[1]+'/frames/*.jpg'))[::int(sys.argv[2])]:
    im=cv2.imread(p); t=time.time()
    st=dict(menu=eyes.menu(im),prompt=eyes.prompt(im),black=eyes.black(im),hp=eyes.health(im),xp=eyes.xp(im),lock=eyes.lock(im),en=eyes.enemies(im)); T+=time.time()-t; n+=1
    s=[f"{k}={v if not isinstance(v,float) else round(v,2)}" if k!='prompt' and k!='lock' else f"{k}={v[0]},{v[1]},{v[2]:.2f}" for k,v in st.items() if v not in (None,False,[])]
    s=' '.join(s)
    if s!=last: print(p[-9:-4],s)
    last=s
print(f"{T/n*1000:.0f} ms/frame all detectors")
