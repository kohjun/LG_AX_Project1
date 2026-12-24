import re,subprocess,sys,os,html,shutil
D=os.path.dirname(os.path.abspath(__file__));sys.path.insert(0,D);import figs
from pypdf import PdfReader
k,out=sys.argv[1:3];R=lambda f:open(os.path.join(D,f),encoding="utf-8").read()
x=open(os.path.join(D,"..","plan_up","num.py"),encoding="utf-8").read();ns={"__file__":__file__};exec(x[:x.index("\no=[]")],ns);S=ns["S"]
body=R(k+".html");o=[]
def cite(m):
    if m[1] not in o:o.append(m[1])
    return f'<span class="nw">[{o.index(m[1])+1}]</span>'
body=re.sub(r"\[\[(\w+)\]\]",cite,body);body=body.replace("{{SRC}}",'<ol class="src">'+"".join(f"<li>{S[i]}</li>" for i in o)+"</ol>")
for n in dir(figs):
    if n.isupper() and callable(getattr(figs,n)):body=body.replace("{{"+n+"}}",getattr(figs,n)())
H=re.findall(r'<h2 id="(s\d+)"[^>]*>(.*?)</h2>',body);css=R("base.css")+R(k+".css")
title={"dev":"UP가전 기능 제작 에이전트 개발 계획서","pitch":"말하면 기능이 생기는 가전 기획서"}[k]
E=[r"C:\Program Files\Google\Chrome\Application\chrome.exe",r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"]
def render(pg):
    b=body.replace("{{TOC}}","".join(f'<a href="#{i}"><span>{re.sub("<.*?>","",s)}</span><i>{pg.get(i,"")}</i></a>' for i,s in H));assert "{{" not in b,re.findall(r"\{\{\w+",b)
    p=os.path.join(D,k+"_v.html");open(p,"w",encoding="utf-8").write(f'<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><title>{title}</title><style>{css}</style></head><body>{b}</body></html>')
    f=os.path.join(D,k+"_v.pdf");os.path.exists(f) and os.remove(f)
    for e in E:
        if not os.path.exists(e):continue
        subprocess.run([e,"--headless=new","--disable-gpu","--no-pdf-header-footer","--generate-pdf-document-outline",f"--user-data-dir={os.path.join(D,'prof_'+k)}",f"--print-to-pdf={f}","file:///"+p.replace("\\","/")],capture_output=True,timeout=50)
        if os.path.exists(f):break
    return PdfReader(f)
def find(r):
    T=[re.sub(r"\s+","",p.extract_text()) for p in r.pages];g={}
    for i,s in H:
        q=re.sub(r"\s+","",html.unescape(re.sub("<.*?>","",s)));n=i[1:]+q
        g[i]=next((a+1 for a,z in enumerate(T) if a and n in z),"?")
    return g
r=render({})
if H:g=find(r);r=render(g);assert find(r)==g;print(g)
print(k,len(r.pages),"쪽");shutil.copy(os.path.join(D,k+"_v.pdf"),out)
