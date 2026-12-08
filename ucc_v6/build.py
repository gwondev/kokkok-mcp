"""콕콕 UCC v6 — 문장(n01~n25) 단위 컷. 갈아끼우기: data.json(rec/marks/hl/숫자), audio/nNN.wav
python3 build.py            전체
python3 build.py shots      장면별 대표 프레임만(out/shots)
ONLY=r_wait,r_ev python3 build.py   그 장면만 다시 찍고 나머지는 재사용
"""
import asyncio, json, os, subprocess, sys, urllib.parse, glob
H=os.path.dirname(os.path.abspath(__file__)); OUT=H+"/out"; TMP=OUT+"/tmp"; os.makedirs(TMP,exist_ok=True); os.makedirs(OUT+"/shots",exist_ok=True)
D=json.load(open(H+"/data.json",encoding="utf-8")); N=json.load(open(H+"/narr.json",encoding="utf-8"))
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
    man=json.load(open(os.path.join(H,D["rec_dir"],"manifest.json")))
    if man.get("hl"): D["hl"]={**D["hl"],**{k:v for k,v in man["hl"].items() if v}}
    return {**{k:D[k] for k in ("n_opps","hl","ver","survey_line") if k in D},"rec":D["rec_dir"],"man":json.load(open(os.path.join(H,D["rec_dir"],"manifest.json"))),"broll":D["broll_dir"],"broll_n":len(glob.glob(os.path.join(H,D["broll_dir"],"*.jpg"))),"kakao":D["kakao_img"],"sents":sc["sents"],"dur":sc["dur"]}
async def render(b,sc,mode):
    from datetime import datetime
    url=f"file://{H}/m.html?s={sc['name']}&d="+urllib.parse.quote(json.dumps(params(sc),ensure_ascii=False))
    pg=await b.new_page(viewport={"width":1920,"height":1080})
    await pg.clock.install(time=datetime(2026,1,1)); await pg.goto(url); await pg.clock.pause_at(datetime(2026,1,1,0,0,5))
    await pg.evaluate("window.__start()")
    n=int(round(sc["dur"]*30))
    if mode=="shots":
        k=int(min(n-5,max(80,n*0.7)))
        for i in range(0,k,3): await pg.clock.run_for(100); await pg.evaluate("t=>window.__frame(t)",(i+3)/30)
        await pg.screenshot(path=f"{OUT}/shots/{sc['name']}.jpg",type="jpeg",quality=80); await pg.close(); return
    fin=f"{TMP}/{sc['name']}.mp4"; tmp=f"{TMP}/{sc['name']}.part.mp4"
    ff=await asyncio.create_subprocess_exec("ffmpeg","-v","error","-y","-f","image2pipe","-framerate","30","-c:v","mjpeg","-i","-",*ENC,"-an",tmp,stdin=asyncio.subprocess.PIPE)
    for i in range(n):
        await pg.evaluate("t=>window.__frame(t)",i/30)
        ff.stdin.write(await pg.screenshot(type="jpeg",quality=92)); await ff.stdin.drain()
        await pg.clock.run_for(33 if i%3 else 34)
    ff.stdin.close(); rc=await ff.wait(); await pg.close()
    if rc==0: os.replace(tmp,fin)
    print("scene",sc["name"],sc["dur"],rc,flush=True)
async def run(mode):
    from playwright.async_api import async_playwright
    P,total=plan(); only=set(filter(None,os.environ.get("ONLY","").split(",")))
    todo=[sc for sc in P if mode=="shots" or not(only and sc["name"] not in only and os.path.exists(f"{TMP}/{sc['name']}.mp4"))]
    async with async_playwright() as p:
        b=await p.chromium.launch(args=["--allow-file-access-from-files"])
        sem=asyncio.Semaphore(4)
        async def one(sc):
            async with sem: await render(b,sc,mode)
        await asyncio.gather(*[one(sc) for sc in todo]); await b.close()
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
