"""실제 사이트를 고해상도 정지 프레임으로 찍는다(2732x1536). 결과: assets/rec/{type,wait,ev,list,cal}/NNN.jpg + manifest.json
python3 rec2.py  (v1.7 배포 뒤 다시 돌리면 실제 화면이 통째로 바뀜)"""
import asyncio, json, os, re, time, shutil
from playwright.async_api import async_playwright
H=os.path.dirname(os.path.abspath(__file__)); R=H+"/assets/rec"
URL="https://kokkok.gwon.run/"; Q="조선대 컴공 4학년이고 광주 살아요. 장학금이랑 IT 공모전 찾아 줘."
async def main():
    if os.path.isdir(R): shutil.rmtree(R)
    for d in ("type","wait","ev","list","cal"): os.makedirs(f"{R}/{d}")
    man={}
    async with async_playwright() as p:
        b=await p.chromium.launch()
        pg=await b.new_page(viewport={"width":1366,"height":768},device_scale_factor=2,locale="ko-KR")
        shot=lambda path: pg.screenshot(path=path,type="jpeg",quality=90)
        await pg.goto(URL,wait_until="networkidle"); await pg.wait_for_timeout(1500)
        box=pg.locator("textarea").first; await box.click(); await pg.wait_for_timeout(300)
        await shot(f"{R}/type/000.jpg")
        for i,ch in enumerate(Q,1):
            await pg.keyboard.type(ch); await shot(f"{R}/type/{i:03d}.jpg")
        man["type"]=len(Q)+1
        t0=time.time(); await pg.keyboard.press("Enter"); n=0
        while True:
            await pg.wait_for_timeout(400); await shot(f"{R}/wait/{n:03d}.jpg"); n+=1
            if await pg.get_by_text("바로 낼 수 있는 곳").count(): break
            if time.time()-t0>150: raise SystemExit("timeout")
        man["wait"]=n; man["wait_sec"]=round(time.time()-t0,1)
        await pg.wait_for_timeout(1500); await shot(f"{R}/result.jpg")
        RECT="""(sel)=>{const c=document.querySelector('article.card');const e=sel=='sum'?document.querySelector('.sum-nums'):sel=='sc'?c.querySelector('.sbar-h').parentElement:c.querySelector(sel);if(!e)return null;const r=e.getBoundingClientRect();const p=sel=='sum'?18:10;return [(r.x-p)/1366,(r.y-p)/768,(r.width+2*p)/1366,(r.height+2*p)/768]}"""
        hl={"sum":await pg.evaluate(RECT,"sum")}
        man["summary_text"]=(await pg.locator("body").inner_text())[:600]
        await pg.locator("article.card [aria-expanded]").first.click(); await pg.wait_for_timeout(1200)
        await pg.mouse.move(683,400)
        top=await pg.evaluate("()=>Math.max(0,Math.round(document.querySelector('article.card').getBoundingClientRect().y-96))")
        k=0; await shot(f"{R}/ev/{k:03d}.jpg"); k+=1
        for i in range(30):
            await pg.mouse.wheel(0,top/30); await pg.wait_for_timeout(40); await shot(f"{R}/ev/{k:03d}.jpg"); k+=1
        await pg.wait_for_timeout(300); await shot(f"{R}/ev/{k:03d}.jpg"); k+=1
        for key,sel in (("cond",".conds"),("src",".quote"),("sc","sc")): hl[key]=await pg.evaluate(RECT,sel)
        man["hl"]=hl
        man["ev"]=k; k=0
        for y in range(50):
            await pg.mouse.wheel(0,14); await pg.wait_for_timeout(40); await shot(f"{R}/list/{k:03d}.jpg"); k+=1
        man["list"]=k
        await pg.goto(URL+"calendar?preset=A",wait_until="networkidle"); await pg.wait_for_timeout(2000); k=0
        await pg.mouse.move(683,400)
        for y in range(60):
            await pg.mouse.wheel(0,8); await pg.wait_for_timeout(40); await shot(f"{R}/cal/{k:03d}.jpg"); k+=1
        man["cal"]=k
        await b.close()
    json.dump(man,open(R+"/manifest.json","w"),ensure_ascii=False,indent=1); print(json.dumps({k:v for k,v in man.items() if k!="summary_text"})); print(man["summary_text"][:300])
asyncio.run(main())
