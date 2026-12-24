import sys,re
from pypdf import PdfReader
sys.stdout.reconfigure(encoding="utf-8")
for f in("dev.pdf","pitch.pdf"):
    r=PdfReader(f);T="\n".join(p.extract_text() for p in r.pages);n=re.sub(r"\s+","",T)
    bad=[w for w in("주차","온가전","BuildFit","디지털트윈","@gmail","kakipoly","—","\ufffd","{{","세계최초","undefined") if w in n]
    L={a.get_object()["/A"]["/URI"] for p in r.pages for a in(p.get("/Annots") or []) if "/URI" in a.get_object().get("/A",{})}
    print(f,len(r.pages),"쪽 | 있으면 안 되는 말",bad,"| 링크",len(L),"| 크기",[round(float(x)/72*25.4) for x in r.pages[0].mediabox[2:]])
