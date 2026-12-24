import re,os
D=os.path.dirname(os.path.abspath(__file__));A=lambda u,t:f'<a href="{u}">{t}</a>'
S={"course":"LG전자 AX SCHOOL AI 어플리케이션 개발자 과정. "+A("https://axschool.co.kr/course-ai-app-developer","axschool.co.kr/course-ai-app-developer"),
"etoday":"이투데이, UP가전 고객 참여(2024-07-23). "+A("https://www.etoday.co.kr/news/view/2382922","etoday.co.kr/news/view/2382922"),
"newdaily":"뉴데일리, UP가전 4년차(2025-12-17). "+A("https://biz.newdaily.co.kr/site/data/html/2025/12/17/2025121700183.html","biz.newdaily.co.kr"),
"up":"LG전자, UP가전 안내와 기능별 적용 모델. "+A("https://www.lge.co.kr/upappliance","lge.co.kr/upappliance")+". 모델군 수는 페이지에 적힌 이름을 센 값입니다.",
"ax":"지디넷코리아, LG전자 사내 AI 에이전트(2026-05-27). "+A("https://zdnet.co.kr/view/?no=20260527175217","zdnet.co.kr"),
"up2":"지디넷코리아, UP가전 2.0(2023-07-25). "+A("https://zdnet.co.kr/view/?no=20230725080153","zdnet.co.kr"),
"claw":"헤럴드경제, LG 씽큐클로(2026-09-05). "+A("https://biz.heraldcorp.com/article/10863474","biz.heraldcorp.com/article/10863474"),
"st":"전자신문, 스마트싱스 글 루틴(2025-07-10). "+A("https://www.etnews.com/20250709000269","etnews.com/20250709000269"),
"nothing":"GSMArena, Nothing Essential Apps 베타(2026-02-10). "+A("https://www.gsmarena.com/nothings_personalized_aigenerated_essential_apps_now_in_beta-news-71496.php","gsmarena.com"),
"iot":"AutoIOT(2025). "+A("https://arxiv.org/abs/2503.05346","arxiv.org/abs/2503.05346")+". GPIoT(2025). "+A("https://arxiv.org/abs/2503.00686","arxiv.org/abs/2503.00686")+". 두 편 모두 초록만 확인했습니다.",
"ul":"UL Solutions, IEC 60335-1 6판 부속서 U 설명. "+A("https://www.ul.com/services/iec-60335-1-ed-6-annex-u-cybersecurity-requirements-connected-appliances","ul.com")+". 규격 원문은 읽지 못했습니다.",
"faq":"LG전자 AX SCHOOL FAQ. "+A("https://axschool.co.kr/faq","axschool.co.kr/faq"),
"minio":"MinIO 공개 저장소(2026-04-25 보관 처리). "+A("https://github.com/minio/minio","github.com/minio/minio"),
"sdk":"LG ThinQ Connect Python SDK 1.0.15, 가전별 정의. "+A("https://github.com/thinq-connect/pythinqconnect","github.com/thinq-connect/pythinqconnect"),
"lg":"LangGraph 문서, 중단과 재개. "+A("https://docs.langchain.com/oss/python/langgraph/interrupts","docs.langchain.com/oss/python/langgraph/interrupts"),
"exaone":"LG AI연구원, K-EXAONE 문서. "+A("https://docs.exaone.ai/ko/docs/k-exaone","docs.exaone.ai/ko/docs/k-exaone")+". 횟수 한도와 이용약관도 같은 곳에 있습니다.",
"aws":"AWS 프리 티어 FAQ. "+A("https://aws.amazon.com/ko/free/free-tier-faqs/","aws.amazon.com/ko/free/free-tier-faqs")}
o=[];T=[open(os.path.join(D,f"t{i}.html"),encoding="utf-8").read() for i in(1,2,3)]
def r(m):
    k=m.group(1);assert k in S,k
    if k not in o:o.append(k)
    return f"[{o.index(k)+1}]"
T=[re.sub(r"\[\[(\w+)\]\]",r,x) for x in T];assert set(o)==set(S),set(S)-set(o)
T[2]=T[2].replace("{{SRC}}",'<ol class="src">\n'+"\n".join(f"<li>{S[k]}</li>" for k in o)+"\n</ol>")
for i,x in enumerate(T):open(os.path.join(D,f"p{i+1}.html"),"w",encoding="utf-8").write(x)
print("출처",len(o),o)
