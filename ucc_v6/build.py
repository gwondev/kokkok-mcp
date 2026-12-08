"""콕콕 UCC v6 — 문장(n01~n25) 단위 컷. 갈아끼우기: data.json(rec/marks/hl/숫자), audio/nNN.wav
python3 build.py            전체
python3 build.py shots      장면별 대표 프레임만(out/shots)
ONLY=r_wait,r_ev python3 build.py   그 장면만 다시 찍고 나머지는 재사용
"""
import asyncio, json, os, subprocess, sys, urllib.parse, glob
H=os.path.dirname(os.path.abspath(__file__)); OUT=H+"/out"; TMP=OUT+"/tmp"; os.makedirs(TMP,exist_ok=True); os.makedirs(OUT+"/shots",exist_ok=True)
D=json.load(open(H+"/data.json",encoding="utf-8")); N=json.load(open(H+"/narr.json",encoding="utf-8"))
M=json.load(open(os.path.join(H,D["rec_marks"])))
ENC=["-c:v","libx264","-preset","veryfast","-crf","18","-pix_fmt","yuv420p","-r","30"]
GAP=0.32
# 장면: (이름, 문장 번호들(1부터))
SCENES=[("open",[1]),("scatter",[2]),("deep",[3]),("tired",[4]),("logo",[5]),("r_in",[6,7]),("r_wait",[8,9]),("beat",[10]),
        ("r_ev",[11,12,13]),("rule",[14]),("diff",[15,16]),("r_cal",[17]),("kakao",[18]),("arch",[19,20]),
        ("deploy",[21]),("bug",[22]),("fix",[23]),("same",[24]),("end",[25])]
def sh(*a): subprocess.run([str(x) for x in a],check=True)
def dur(f): return float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",f]).decode())
def adur(i):
    p=f"{H}/audio/n{i:02d}.wav"
    return dur(p) if os.path.exists(p) else max(2.0,len(N[i-1])*0.16)
def plan():
    out=[]; t0=0.0
    for name,ids in SCENES:
        t=0.25; sents=[]
        for i in ids:
            sents.append({"i":i,"t":round(t,2),"text":N[i-1]}); t+=adur(i)+GAP
        d=round(t+(1.6 if name=="end" else 0.1),2)
        out.append({"name":name,"sents":sents,"dur":d,"start":round(t0,2)}); t0+=d
    return out,t0
def params(sc):
    return {**{k:D[k] for k in ("n_opps","hl","ver","survey_line") if k in D},"rec":D["rec_video"],"broll":D["broll"],"kakao":D["kakao_img"],"m":M,"sents":sc["sents"],"dur":sc["dur"]}
async def run(mode):
    from playwright.async_api import async_playwright
    P,total=plan(); only=set(filter(None,os.environ.get("ONLY","").split(",")))
    async with async_playwright() as p:
        b=await p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required","--allow-file-access-from-files"])
        for sc in P:
            url=f"file://{H}/m.html?s={sc['name']}&d="+urllib.parse.quote(json.dumps(params(sc),ensure_ascii=False))
            if mode=="shots":
                pg=await b.new_page(viewport={"width":1920,"height":1080}); await pg.goto(url)
                await pg.wait_for_timeout(int(min(sc["dur"]-0.3,max(2.6,sc["dur"]*0.7))*1000))
                await pg.screenshot(path=f"{OUT}/shots/{sc['name']}.jpg",type="jpeg",quality=80); await pg.close(); continue
            fin=f"{TMP}/{sc['name']}.mp4"
            if only and sc["name"] not in only and os.path.exists(fin): continue
            vd=f"{TMP}/v_{sc['name']}"; os.makedirs(vd,exist_ok=True)
            for f in glob.glob(vd+"/*.webm"): os.remove(f)
            ctx=await b.new_context(viewport={"width":1920,"height":1080},record_video_dir=vd,record_video_size={"width":1920,"height":1080})
            pg=await ctx.new_page(); await pg.goto(url); await pg.wait_for_timeout(int((sc["dur"]+0.7)*1000)); await ctx.close()
            webm=glob.glob(vd+"/*.webm")[0]; tmp=f"{TMP}/{sc['name']}.part.mp4"
            sh("ffmpeg","-v","error","-y","-ss","0.4","-i",webm,"-t",f"{sc['dur']:.2f}","-vf","fps=30,format=yuv420p",*ENC,"-an",tmp); os.replace(tmp,fin)
            print("scene",sc["name"],sc["dur"],flush=True)
        await b.close()
    if mode=="shots": return
    lst=TMP+"/list.txt"; open(lst,"w").write("".join(f"file '{TMP}/{s['name']}.mp4'\n" for s in P))
    sh("ffmpeg","-v","error","-y","-f","concat","-safe","0","-i",lst,"-c","copy",TMP+"/video.mp4")
    ins,fl,mix=[],[],[]; k=1; srt=[]; n=1
    def st(t): ms=int(round(t*1000)); return f"{ms//3600000:02d}:{ms//60000%60:02d}:{ms//1000%60:02d},{ms%1000:03d}"
    for sc in P:
        for s in sc["sents"]:
            a=f"{H}/audio/n{s['i']:02d}.wav"; t=sc["start"]+s["t"]
            srt.append(f"{n}\n{st(t)} --> {st(t+adur(s['i']))}\n{s['text']}\n"); n+=1
            if os.path.exists(a):
                ins+=["-i",a]; ms=int(t*1000); fl.append(f"[{k}:a]aresample=48000,adelay={ms}|{ms}[n{k}]"); mix.append(f"[n{k}]"); k+=1
    open(OUT+"/kokkok_ucc.srt","w",encoding="utf-8").write("\n".join(srt))
    bgm=H+"/audio/bgm.mp3"
    if os.path.exists(bgm):
        ins+=["-stream_loop","-1","-i",bgm]; fl.append(f"[{k}:a]aresample=48000,volume={0.12 if mix else 0.4},afade=t=in:d=1.2,afade=t=out:st={total-2.5:.2f}:d=2.5[bg]"); mix.append("[bg]")
    final=OUT+"/kokkok_ucc.mp4"
    if mix:
        fc=";".join(fl)+f";{''.join(mix)}amix=inputs={len(mix)}:normalize=0,alimiter=limit=0.89:level=false,atrim=0:{total:.2f}[a]"
        sh("ffmpeg","-v","error","-y","-i",TMP+"/video.mp4",*ins,"-filter_complex",fc,"-map","0:v","-map","[a]","-c:v","copy","-c:a","aac","-b:a","192k","-t",f"{total:.2f}","-movflags","+faststart",final)
    else: sh("cp",TMP+"/video.mp4",final)
    print("완성",final,f"{dur(final):.1f}초")
asyncio.run(run(sys.argv[1] if len(sys.argv)>1 else "all"))
