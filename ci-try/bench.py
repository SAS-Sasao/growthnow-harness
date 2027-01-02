import sys,pathlib,tempfile,time,os
sys.path[:0]=['tools','tests/tools','src',"../ci-try"]; os.environ['RENDER_JOBS']='1'
import test_render as T, render
S=pathlib.Path(tempfile.mkdtemp())
d=pathlib.Path(tempfile.mkdtemp(dir=S)); root=T.make(d,T.SLIDE_FILES,word=False)
def go(n):
    t=time.process_time(); render.render(root,root/n,office_fit='off'); a=time.process_time()-t
    print(n,'render',round(a,1),flush=True)
go('a'); go('b')
import fast; fast.patch(); go('c'); go('d')
