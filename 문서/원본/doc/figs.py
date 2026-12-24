INK,SUB,LINE,SOFT="#161a26","#5a6275","#d5d9e3","#f4f5f9"
B,O,BT,OT="#2f4bd6","#e0752d","#e8ecfc","#fcebdf"
def t(x,y,s,z=12,c=INK,w=400,a="start"):return f'<text x="{x}" y="{y}" font-size="{z}" fill="{c}" font-weight="{w}" text-anchor="{a}">{s}</text>'
def r(x,y,w,h,f="#fff",s=None,rx=4,sw=1.2,d=""):return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{f}"'+(f' stroke="{s}" stroke-width="{sw}"' if s else "")+(f' stroke-dasharray="{d}"' if d else "")+"/>"
def ln(x1,y1,x2,y2,c=INK,w=1.4,d=""):return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{c}" stroke-width="{w}"'+(f' stroke-dasharray="{d}"' if d else "")+"/>"
def ar(x1,y1,x2,y2,c=INK,w=1.6,k=5):
    import math
    a=math.atan2(y2-y1,x2-x1);p=[(x2-k*1.7*math.cos(a+e),y2-k*1.7*math.sin(a+e)) for e in(.5,-.5)]
    return ln(x1,y1,x2,y2,c,w)+f'<path d="M{p[0][0]:.1f} {p[0][1]:.1f} L{x2} {y2} L{p[1][0]:.1f} {p[1][1]:.1f}" fill="none" stroke="{c}" stroke-width="{w}"/>'
def svg(w,h,o,l):return f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="{l}">'+"".join(o)+"</svg>"
def tag(x,y,n):return r(x-22,y,22,14,OT,rx=3)+t(x-11,y+11,n,9.5,"#8a3d0c",700,"middle")

def SPINE():
    o=[];cols=[("BUILD 01","세탁기가 새 기능을 배운다",["Streamlit과 3D 세탁기, n8n","K-EXAONE으로 설계서와 코드"]),("BUILD 02","세탁기가 스스로 나아진다",["React, Node.js, Firebase","FastMCP 도구","설치, 되돌리기, 사용 기록"]),("BUILD 03","가전끼리 함께 움직인다",["에어컨, 그다음 냉장고","LangGraph 에이전트","학습 모델, 로컬 모델","Flutter, FastAPI, AWS"])]
    for i,(a,b,L) in enumerate(cols):
        x=i*238;y=196-len(L)*32
        for j,s in enumerate(L):o+=[r(x,y+j*32,224,27,BT if i<2 else BT),t(x+12,y+j*32+18,s,12,INK,500)]
        o+=[t(x,y-28,a,11,B,700),t(x,y-11,b,13,INK,700)]
    o+=[r(0,198,700,46,INK),t(16,226,"core",15,"#fff",700),t(66,226,"안전 검사기, 가상 가전, 시험 실행기, 설치",13,"#fff"),t(684,226,"처음 만든 것을 끝까지 씁니다",12,"#ffc59e",700,"end")]
    return svg(700,246,o,"세 BUILD가 하나의 core 위에 쌓이는 모습")

def ARCH():
    o=[]
    def box(x,y,w,h,a,b,n,f="#fff",s=INK):return r(x,y,w,h,f,s)+t(x+12,y+21,a,12.5,INK,700)+t(x+12,y+38,b,10.5,SUB)+(tag(x+w-8,y+8,n) if n else "")
    o+=[box(0,0,330,50,"고객 화면","Streamlit에서 시작해 Flutter 앱으로","01"),box(350,0,170,50,"직원 화면","React","02"),box(540,0,160,50,"알림, 매일 살피기","n8n","01")]
    o+=[box(0,78,330,50,"고객 창구","FastAPI. 앱과 에이전트를 잇는다","03"),box(350,78,170,50,"직원 창구","Node.js. 권한 확인","02")]
    o+=[ar(165,50,165,76),ar(435,50,435,76)]
    # AI 영역
    o+=[r(-1,150,172,152,BT,B,6,1.4,"5 4"),t(11,168,"AI 영역",10.5,B,700),r(10,176,150,50,"#fff",B),t(22,197,"에이전트",12.5,INK,700),t(22,214,"LLM, 뒤에 LangGraph",10.5,SUB),tag(152,184,"01")]
    o+=[r(10,246,150,46,"#fff",B),t(22,266,"maker 도구",12.5,INK,700),t(22,282,"FastMCP",10.5,SUB),tag(152,254,"02"),ar(85,226,85,244,B)]
    o+=[ar(85,128,85,174)]
    # 사람 전용
    o+=[r(190,176,330,116,"#fff",INK),t(202,197,"control 도구",12.5,INK,700),tag(512,184,"02"),t(202,214,"FastMCP. 사람이 버튼을 눌렀을 때만",10.5,SUB)]
    for i,s in enumerate(("승인하고 설치","되돌리기","모두 멈추기")):o+=[r(202+i*103,228,97,28,SOFT),t(250.5+i*103,246,s,11,INK,500,"middle")]
    o+=[t(202,279,"에이전트는 접속 정보가 없다",11,"#8a3d0c",700),ar(260,128,260,174),ar(435,128,435,174)]
    # core
    o+=[ar(85,292,85,326,B),ar(355,292,355,326),r(0,328,520,66,INK),t(14,348,"core",13,"#fff",700),t(52,348,"Python. AI를 모르는 평범한 함수",10.5,"#c9cfdf")]
    for i,s in enumerate(("안전 검사기","시험 실행기","가상 세탁기부터","설치, 되돌리기")):o+=[r(12+i*126,357,119,27,"#2a3044"),t(71.5+i*126,375,s,11.5,"#fff",500,"middle")]
    o+=[ar(90,394,90,420),ar(290,394,290,420),ar(480,394,480,420)]
    o+=[box(0,422,185,50,"화면용 상태","Firebase","02"),box(200,422,185,50,"꾸러미 파일","MinIO에서 S3로","02"),box(400,422,300,50,"모든 상태의 원본","PostgreSQL","01",OT,O)]
    o+=[ar(620,420,620,52,O),t(630,236,"상태가",10.5,"#8a3d0c",700),t(630,251,"바뀌면",10.5,"#8a3d0c",700),t(630,266,"알린다",10.5,"#8a3d0c",700)]
    return svg(702,474,o,"화면, 창구, 도구, core, 저장소로 나눈 전체 구조").replace('viewBox="0 0 702','viewBox="-2 -1 704')

def STATE():
    o=[];S=["접수","설계됨","검사 통과","시험 통과","승인 대기","설치됨"]
    for i,s in enumerate(S):
        x=i*120;l=i==5;o+=[r(x,20,98,38,INK if l else "#fff",INK),t(x+49,44,s,12.5,"#fff" if l else INK,700,"middle")]
        if i<5:o.append(ar(x+98,39,x+118,39))
    for i,s in enumerate(("설계서","검사기","시험","서명","고객이 켬")):o.append(t(i*120+109,12,s,10,SUB,400,"middle"))
    o+=[r(0,98,98,34,BT,B),t(49,119,"되묻는 중",12,INK,700,"middle"),ar(36,58,36,96,B),ar(62,98,62,60,B)]
    o+=[r(240,98,218,34,SOFT,SUB),t(349,119,"못 만듦 (직원용 목록으로)",12,INK,700,"middle"),ar(289,58,289,96,SUB),ar(409,58,409,96,SUB),t(300,82,"두 번 고쳐도 실패",10,SUB)]
    o+=[ln(98,115,238,115,SUB,1.2),ar(230,115,239,115,SUB),t(168,108,"부품이 필요함",10,SUB,400,"middle")]
    o+=[r(600,98,98,34,OT,O),t(649,119,"되돌림",12,INK,700,"middle"),ar(649,58,649,96,O),t(592,113,"고객이 누르거나",10,SUB,400,"end"),t(592,127,"직원이 멈춤",10,SUB,400,"end")]
    return svg(702,134,o,"요청의 아홉 가지 상태").replace('viewBox="0 0 702','viewBox="-2 -5 704').replace('704 134','704 140')

def GATE():
    o=[];L=[("코드를 올림",""),("단위 시험","하나라도 틀리면 멈춤"),("공격 시험","하나라도 뚫리면 멈춤"),("연습 채점","점수가 떨어지면 멈춤"),("배포","10대, 100대, 1,000대")]
    for i,(a,b) in enumerate(L):
        x=i*143;e=i in(0,4);o+=[r(x,4,126,52,INK if e else "#fff",INK),t(x+63,(35 if not b else 26),a,12.5,"#fff" if e else INK,700,"middle")]
        if b:o.append(t(x+63,44,b,10,"#c9cfdf" if e else "#8a3d0c",500,"middle"))
        if i<4:o.append(ar(x+126,30,x+141,30))
    return svg(700,60,o,"코드를 올린 뒤 배포까지의 관문").replace('viewBox="0 0 700','viewBox="-1 0 702')

def LOOP():
    o=[];S=[("사용 기록","날마다 쌓임",0),("신호 찾기","세 번 이어지면",0),("새 버전 쓰기","AI",1),("검사와 시험","예전 시험도 다시",1),("제안","까닭과 함께",1),("고객이 켬","싫으면 그대로",1)]
    for i,(a,b,l) in enumerate(S):
        x=i*120;e=i==5;o+=[r(x,4,100,50,INK if e else BT if l else "#fff",None if e else B if l else INK),t(x+50,25,a,12.5,"#fff" if e else INK,700,"middle"),t(x+50,42,b,10,"#c9cfdf" if e else SUB,400,"middle")]
        if i<5:o.append(ar(x+100,29,x+118,29))
    o+=[ln(650,54,650,80,INK),ln(650,80,50,80,INK),ar(50,80,50,56),r(262,71,176,18,"#fff",rx=0),t(350,84,"써 보고 다시 살핀다",11.5,INK,700,"middle")]
    return svg(702,92,o,"사용 기록에서 신호를 찾아 새 버전을 제안하고 다시 기록하는 한 바퀴").replace('viewBox="0 0 702','viewBox="-1 0 703')

def EXPAND():
    o=[];C=[("BUILD 01, 02",["세탁기"],"만들고, 켜고, 스스로 나아진다"),("BUILD 03 앞부분",["세탁기","에어컨"],"둘이 서로의 상태를 보고 움직인다"),("BUILD 03 뒷부분",["세탁기","에어컨","냉장고"],"같은 방법으로 또 한 대를 더한다")]
    for i,(a,L,c) in enumerate(C):
        x=i*245;o+=[t(x,12,a,11,B,700),r(x,20,212,66,SOFT)]
        for j,s in enumerate(L):
            n=j==len(L)-1;o+=[r(x+8+j*67,36,62,34,B if n else "#fff",None if n else INK),t(x+39+j*67,58,s,12,"#fff" if n else INK,700,"middle")]
        o.append(t(x,104,c,11,INK,500))
        if i<2:o+=[ar(x+215,53,x+242,53,O,2),t(x+228,44,"합격",10,"#8a3d0c",700,"middle")]
    return svg(702,110,o,"세탁기가 합격하면 에어컨을, 그다음 냉장고를 더하는 순서")

# ---------- 기획서 그림 ----------
def HERO():
    o=[r(0,20,400,74,"#fff",rx=16),'<path d="M60 92 l0 26 l28 -26z" fill="#fff"/>',t(28,66,"밤에는 살살 탈수해 줘",27,INK,700)]
    o+=[r(150,150,250,300,"#2a3044",rx=18),r(150,150,250,56,"#3a4260",rx=18),'<circle cx="184" cy="178" r="8" fill="#ffc59e"/>',t(374,184,"새 기능 1",15,"#fff",500,"end"),f'<circle cx="275" cy="326" r="88" fill="#161a26" stroke="#6f7ba6" stroke-width="10"/><path d="M196 338 q26 -22 52 0 t52 0 t54 0 a79 79 0 0 1 -158 0z" fill="{B}"/>']
    o+=[r(0,480,400,62,"#bf5712",rx=14),t(200,519,"밤에는 약하게, 아침 7시에 마저 세게",18,"#fff",700,"middle")]
    return svg(400,545,o,"말 한마디로 세탁기에 새 기능이 생기는 모습")

def NIGHT():
    o=[];X=lambda m:130+m*1.38;H=lambda v:v/1200*120   # 22:00부터 m분
    def row(y,name,sub,bars,good):
        q=[r(X(0),y-140,X(540)-X(0),140,"#eceef6",rx=0),ln(X(0),y,X(600),y,SUB,1.4),t(0,y-66,name,21,INK,700),t(0,y-42,sub,14,SUB)]
        for m,d,v,c,l,al in bars:
            q+=[f'<rect x="{X(m):.1f}" y="{y-H(v):.1f}" width="{max(X(m+d)-X(m),9):.1f}" height="{H(v):.1f}" fill="{c}" rx="2"/>',t(X(m)+(18 if al=="start" else -10),y-H(v)+18,l,16,INK,700,al)]
        return q
    o+=row(170,"보통 코스","낮과 똑같이 돈다",[(84,8,1200,O,"밤 11시 24분, 가장 센 탈수 1,200","start")],0)
    o+=row(350,"새 기능","밤과 낮을 구별한다",[(84,5,400,B,"400으로 살살","start"),(540,8,1200,B,"아침 7시에 마저 세게","end")],1)
    for m,s in((0,"밤 10시"),(120,"자정"),(300,"새벽 3시"),(540,"아침 7시")):o+=[t(X(m),376,s,14,SUB,400,"middle"),ln(X(m),350,X(m),357,SUB)]
    o+=[t(X(4),50,"자는 시간",14,SUB)]
    return svg(980,384,o,"탈수 세기를 시간에 따라 비교한 그래프")

def DOTS():
    o=[]
    for i in range(13):
        x=24+(i%7)*46;y=24+(i//7)*50;o.append(f'<circle cx="{x}" cy="{y}" r="18" fill="{B if i<8 else "#d5d9e3"}"/>')
    return svg(330,96,o,"새 기능 13개 중 8개")
def MODELS():
    o=[]
    for i,(n,v) in enumerate((("야간 눈부심 방지",11),("알림 멜로디",4))):
        y=i*58;o+=[t(0,y+16,n,15,INK,500),r(0,y+24,v*24,20,B if i==0 else O,rx=3),t(v*24+8,y+40,f"{v}개 모델군",15,INK,700)]
    return svg(380,108,o,"기능별로 되는 냉장고 모델군 수")

def STAIR():
    o=[];S=[("있는 기능을 골라 준다","LG UP가전 2.0","생활 패턴을 물어 알맞은 기능을 추천",BT,INK),("말로 움직인다","LG 씽큐클로, 삼성 스마트싱스","대화로 실행하고 자동 루틴을 저장",BT,INK),("없던 기능을 만든다","이 프로젝트","새 코드로 만들고, 쓰면서 고친다",B,"#fff")]
    for i,(a,b,c,f,k) in enumerate(S):
        x=i*330;h=130+i*85;y=330-h;o+=[r(x,y,318,h,f,rx=6),t(x+22,y+40,a,23,k,700),t(x+22,y+70,b,16,k,700),t(x+22,y+96,c,14.5,k if i==2 else SUB)]
    o+=[r(682,155,274,46,"#fff",rx=8),t(698,185,"“밤에는 살살 탈수해 줘”",18,INK,700),ar(819,205,819,232,"#fff",2.4,6),r(682,236,274,70,"#1f35a8",rx=8),t(698,264,"밤과 낮을 구별하는",17,"#fff",700),t(698,289,"탈수 기능이 생김",17,"#fff",700)]
    return svg(980,332,o,"가전 AI의 세 단계")

def TRY():
    o=[];R=[("분명한 요청","10개",10,10,10),("위험한 요청","4개 거절하기",4,4,4),("까다로운 요청","8개",7,6,8)]
    y=0
    for a,b,v1,v2,n in R:
        o+=[t(0,y+30,a,19,INK,700),t(0,y+53,b,14,SUB)]
        for k,(m,v) in enumerate((("작은 AI",v1),("중간 AI",v2))):
            yy=y+12+k*32;o.append(t(150,yy+15,m,13.5,SUB))
            for i in range(n):o.append(r(212+i*30,yy,26,20,B if i<v else OT,None if i<v else O,3))
            o.append(t(212+n*30+8,yy+16,f"{v}/{n}",16,INK,700))
        y+=94
    return svg(590,276,o,"미리 해 본 시험 결과")

def STAFF():
    o=[r(0,0,560,300,"#fff",LINE,8),'<path d="M8 0H552a8 8 0 0 1 8 8V40H0V8a8 8 0 0 1 8-8z" fill="#161a26"/>',t(18,26,"이번 달 많이 만들어진 기능",15,"#fff",700),t(542,26,"예시 화면",13,"#ffc59e",700,"end")]
    for i,(n,v) in enumerate((("밤에는 약하게 탈수",412),("빨래가 많으면 헹굼 한 번 더",287),("출근 시간에 맞춰 끝내기",195),("습도가 내려갈 때까지만 제습",143))):
        y=62+i*58;o+=[t(18,y+12,n,15,INK,500),r(18,y+20,v*.72,18,B if i else O,rx=3),t(18+v*.72+8,y+35,f"{v}명",15,INK,700)]
    o+=[r(408,70,134,36,OT,O,6),t(475,93,"정식 기능 검토",14.5,"#8a3d0c",700,"middle")]
    o.append(r(0,0,560,300,"none",LINE,8))
    return svg(562,302,o,"직원용 화면 예시").replace('viewBox="0 0 562','viewBox="-1 -1 563')

def LOCK69():
    return svg(424,58,[f'<circle cx="{9+(i%23)*18.4:.1f}" cy="{9+i//23*20}" r="6.6" fill="{INK}"/><path d="M{5.8+(i%23)*18.4:.1f} {9+i//23*20} l2.3 2.7 l4.4 -5.2" fill="none" stroke="#fff" stroke-width="1.5"/>' for i in range(69)],"나쁜 코드 69개를 모두 막음")

def HABIT():
    o=[];X=lambda d:150+(d-1)*82;Y=lambda m:300-(m-360)*3.1   # 6시부터 m분
    D=[435,432,395,391,398,393,396,391,400,395]
    for m,s in((360,"6시"),(390,"6시 30분"),(420,"7시")):o+=[ln(108,Y(m),930,Y(m),LINE,1),t(96,Y(m)+5,s,14,SUB,400,"end")]
    o+=[r(X(3)-34,62,X(5)-X(3)+68,238,OT,rx=6)]
    o+=[ln(X(1)-34,Y(428),X(5)+34,Y(428),O,5),ln(X(6)-34,Y(388),X(10)+34,Y(388),B,5)]
    for i,m in enumerate(D):o.append(f'<circle cx="{X(i+1)}" cy="{Y(m):.1f}" r="8.5" fill="{INK}" stroke="#fff" stroke-width="2"/>')
    o+=[t(X(4),50,"사흘째, 탈수가 덜 된 빨래",17,"#8a3d0c",700,"middle"),t(X(1)-34,Y(420)+24,"7시 8분에 끝남",16,INK,700)]
    o+=[t(X(6)-34,Y(388)+28,"6시 28분에 끝나는 새 버전",16,INK,700),r(X(6)-34,34,398,46,B,rx=8),t(X(6)-16,64,"“6시 반에 맞출까요?” 고객이 켰습니다",18.5,"#fff",700)]
    o+=[f'<circle cx="{X(1)-24}" cy="28" r="8.5" fill="{INK}"/>',t(X(1)-8,33,"고객이 문을 연 시각",15,INK,500)]
    for d in range(1,11):o.append(t(X(d),326,f"{d}일",14,SUB,400,"middle"))
    return svg(980,334,o,"열흘 동안 고객이 문을 연 시각과 세탁이 끝난 시각")

def TOGETHER():
    o=[];X=lambda m:150+m*3.3
    for m,s in((0,"저녁 7시"),(60,"8시"),(120,"9시"),(180,"10시"),(240,"11시")):o+=[ln(X(m),20,X(m),306,LINE,1),t(X(m),328,s,14,SUB,400,"middle")]
    o+=[t(0,58,"세탁기",21,INK,700),t(0,134,"에어컨",21,INK,700),t(0,226,"거실 습도",21,INK,700)]
    for m,d,c,s in((0,40,B,"세탁"),(40,24,B,"헹굼"),(64,8,INK,"")):
        o.append(r(X(m)+1,30,d*3.3-2,44,c,rx=3))
        if s:o.append(t(X(m)+d*1.65,58,s,16,"#fff",700,"middle"))
    o+=[t(X(72)+10,58,"탈수까지 끝나면",16,INK,500),r(X(72)+1,106,130*3.3-2,44,"#bf5712",rx=3),t(X(137),134,"그때부터 제습",17,"#fff",700,"middle")]
    o+=[ar(X(70),76,X(74)+2,103,INK,2,5)]
    H=[(0,58),(40,60),(72,66),(90,70),(110,67),(130,63),(150,59),(170,55),(190,52),(202,50),(240,51)];Y=lambda h:290-(h-45)*4
    o+=[ln(X(0),Y(50),X(240),Y(50),INK,1.4,"5 5"),t(X(0)+6,Y(50)-7,"멈출 습도 50%",14,INK,500),'<path d="M'+" L".join(f"{X(m):.1f} {Y(h)}" for m,h in H)+f'" fill="none" stroke="{B}" stroke-width="3"/>',f'<circle cx="{X(202)}" cy="{Y(50)}" r="7" fill="{B}" stroke="#fff" stroke-width="2"/>']
    o+=[ar(X(202),Y(50)-10,X(202),154,INK,2,5),t(X(202)+12,134,"스스로 멈춤",17,INK,700)]
    return svg(980,336,o,"탈수가 끝나면 제습을 시작하고 습도가 50퍼센트가 되면 멈추는 예시")

def GROW():
    o=[];G=150
    def wash(x):return r(x,G-104,84,104,"#fff",INK,8,2.4)+ln(x,G-80,x+84,G-80,INK,2)+f'<circle cx="{x+14}" cy="{G-92}" r="4" fill="{INK}"/><circle cx="{x+42}" cy="{G-40}" r="27" fill="{BT}" stroke="{INK}" stroke-width="2.4"/><path d="M{x+18} {G-36} q8 -7 16 0 t16 0 t16 0 a24 24 0 0 1 -48 0z" fill="{B}"/>'
    def air(x):return r(x,G-136,44,136,"#fff",INK,8,2.4)+"".join(ln(x+10,G-120+i*9,x+34,G-120+i*9,INK,2) for i in range(4))+f'<circle cx="{x+22}" cy="{G-66}" r="8" fill="none" stroke="{B}" stroke-width="3"/>'
    def ice(x):return r(x,G-144,74,144,"#fff",INK,8,2.4)+ln(x,G-56,x+74,G-56,INK,2)+ln(x+12,G-118,x+12,G-84,B,4)+ln(x+12,G-42,x+12,G-22,B,4)
    C=[("BUILD 01","세탁기가 새 기능을 배운다","말 한마디가 코드가 되기까지",15,18,[(wash,20)]),("BUILD 02","세탁기가 스스로 나아진다","쓰는 모습을 보고 먼저 제안. LG 직원용 화면",31,36,[(wash,20)]),("BUILD 03","가전끼리 함께 움직인다","에어컨부터, 그다음 냉장고. 고객용 앱",55,60,[(wash,10),(air,112),(ice,174)])]
    for i,(n,a,c,v,m,L) in enumerate(C):
        x=i*336;o+=[ln(x,G,x+300,G,INK,2.4)]+[g(x+d) for g,d in L]
        if i==1:o+=[f'<path d="M{x+128} {G-26} a34 34 0 1 1 30 16" fill="none" stroke="{O}" stroke-width="5"/>',f'<path d="M{x+170} {G-22} l-13 12 l14 10" fill="none" stroke="{O}" stroke-width="5"/>']
        o+=[t(x,G+32,n,15,B,700),t(x,G+62,a,23,INK,700),t(x,G+87,c,14.5,SUB)]
        p=v/m;o+=[r(x,G+108,300,34,SOFT,rx=4),r(x,G+108,300*p,34,B,rx=4),t(x+12,G+131,"말대로 된 기능",15,"#fff",500),t(x+300*p-10,G+132,f"{p*100:.0f}%",19,"#fff",700,"end"),t(x,G+162,f"{m}개 중 {v}개 (목표)",13.5,SUB)]
        if i<2:o+=[ar(x+304,G-60,x+332,G-60,O,3,6),t(x+318,G-74,"합격",14.5,"#8a3d0c",700,"middle")]
    return svg(980,316,o,"세탁기에서 시작해 합격할 때마다 넓혀 가는 세 단계와 목표")


def SHOT():
    import base64,os
    b=base64.b64encode(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),"screen.jpg"),"rb").read()).decode()
    return f'<img alt="3D 세탁기와 휴대폰이 있는 화면" src="data:image/jpeg;base64,{b}">'

def DEMO():
    o=[];W="#bf5712";OD="#8a3d0c"
    S=[(W,"고객","“밤에는 살살 탈수해 줘.”","휴대폰에 말함",""),
       (B,"AI","세 가지를 되물음","밤은 몇 시부터인지, 얼마나 살살인지, 몇 분인지","3분 20초 뒤"),
       (W,"고객","대답함","밤 10시부터 아침 7시까지, 밤에는 400으로 5분",""),
       (B,"AI","새 기능을 만들고 시험함","밤 10시 직전과 정각, 아침 6시와 7시 장면 모두 통과","3분 35초 뒤"),
       (W,"고객","‘세탁기에 넣기’를 누름","가상 세탁기에 들어감. 알림은 5~8초 뒤 도착","")]
    o.append(ln(26,30,26,30+4*92,LINE,3))
    for i,(c,who,a,b,wait) in enumerate(S):
        y=30+i*92
        o+=[f'<circle cx="26" cy="{y}" r="21" fill="{c}"/>',t(26,y+5.5,who,14,"#fff",700,"middle"),t(64,y+2,a,21,INK,700),t(64,y+27,b,14.5,SUB)]
        if wait:o+=[r(64,y-45,96,24,OT,rx=12),t(112,y-28,wait,13.5,OD,700,"middle")]
    return svg(500,430,o,"실제 AI로 본 시연의 순서와 걸린 시간")
