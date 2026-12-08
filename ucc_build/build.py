"""콕콕 UCC 빌드 — 장면별로 만들어 이어 붙인다. 갈아끼우기:
- 실제 화면: ../ucc_rec/rec.py로 다시 녹화 → data.json의 rec_video/rec_marks 경로만 바꾸고 다시 빌드
- 설문·실측 숫자: data.json 수정 → 다시 빌드
- 내레이션: audio/S1.wav … S8.wav(있으면 그 길이에 맞춤), 배경음: audio/bgm.mp3
- B-roll: assets/broll.mp4 또는 .png (S1 배경)
사용: python3 build.py   → out/kokkok_ucc.mp4, out/kokkok_ucc.srt
"""
import asyncio, json, os, subprocess, urllib.parse, glob

HERE = os.path.dirname(os.path.abspath(__file__))
D = json.load(open(os.path.join(HERE, "data.json"), encoding="utf-8"))
SC = json.load(open(os.path.join(HERE, "script.json"), encoding="utf-8"))
OUT = os.path.join(HERE, "out"); TMP = os.path.join(OUT, "tmp")
os.makedirs(TMP, exist_ok=True)
W, H, FPS = 1920, 1080, 30
ENC = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-r", str(FPS)]


def sh(*a):
    subprocess.run([str(x) for x in a], check=True)


def dur(f):
    return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", f]).decode())


def audio_for(sid):
    for ext in ("wav", "mp3", "m4a"):
        p = os.path.join(HERE, "audio", f"{sid}.{ext}")
        if os.path.exists(p):
            return p
    return None


def scene_len(s):
    a = audio_for(s["id"])
    return max(s["sec"] * 0.5, dur(a) + 1.6) if a else s["sec"]


async def record_html(jobs):
    """jobs: [(name, scene, params, seconds)] → TMP/name.mp4"""
    from playwright.async_api import async_playwright
    async with async_playwright() as p:
        b = await p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required", "--allow-file-access-from-files"])
        for name, scene, params, sec in jobs:
            if os.environ.get("REUSE") and os.path.exists(os.path.join(TMP, name + ".mp4")):
                continue  # REUSE=1: 이미 만든 모션 장면은 그대로(실제 화면·숫자만 바꿀 때)
            vd = os.path.join(TMP, "v_" + name)
            os.makedirs(vd, exist_ok=True)
            ctx = await b.new_context(viewport={"width": W, "height": H}, record_video_dir=vd, record_video_size={"width": W, "height": H})
            pg = await ctx.new_page()
            q = urllib.parse.quote(json.dumps(params, ensure_ascii=False))
            await pg.goto(f"file://{HERE}/motion.html?scene={scene}&d={q}")
            await pg.wait_for_timeout(int((sec + 0.6) * 1000))
            await ctx.close()
            webm = glob.glob(vd + "/*.webm")[0]
            sh("ffmpeg", "-v", "error", "-y", "-ss", "0.45", "-i", webm, "-t", f"{sec:.2f}", *ENC, os.path.join(TMP, name + ".mp4"))
        await b.close()


def overlay_png(name, label=""):
    """투명 오버레이 PNG(실제 화면 배지 + 라벨)"""
    from playwright.sync_api import sync_playwright
    out = os.path.join(TMP, name + ".png")
    with sync_playwright() as p:
        b = p.chromium.launch(); pg = b.new_page(viewport={"width": W, "height": H})
        q = urllib.parse.quote(json.dumps({"label": label}, ensure_ascii=False))
        pg.goto(f"file://{HERE}/motion.html?scene=OV&d={q}"); pg.wait_for_timeout(300)
        pg.screenshot(path=out, omit_background=True); b.close()
    return out


def real_clip(name, parts, total, label):
    """parts: [(start, end, speed)] 녹화 구간 → 콘텐츠 열 확대 + 배지, total 길이에 맞춰 마지막 프레임 유지"""
    rec = os.path.join(HERE, D["rec_video"])
    cx, cy, cw, ch = D["crop"]  # 1366x768 녹화 좌표
    V = f"crop=1366:768:0:0,crop={cw}:{ch}:{cx}:{cy},scale={W}:{H}:flags=lanczos,fps={FPS}"
    segs, fc = [], ""
    for i, (a, b2, sp) in enumerate(parts):
        fc += f"[0:v]trim={a}:{b2},setpts=(PTS-STARTPTS)/{sp},{V}[p{i}];"
        segs.append(f"[p{i}]")
    fc += "".join(segs) + f"concat=n={len(parts)}:v=1:a=0[c];[c]tpad=stop_mode=clone:stop_duration=60[cc];[cc][1:v]overlay=0:0[v]"
    sh("ffmpeg", "-v", "error", "-y", "-i", rec, "-i", overlay_png("ov_" + name, label), "-filter_complex", fc,
       "-map", "[v]", "-t", f"{total:.2f}", *ENC, os.path.join(TMP, name + ".mp4"))


def ass_time(t):
    h = int(t // 3600); m = int(t % 3600 // 60); s = t % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def srt_time(t):
    ms = int(round(t * 1000)); return f"{ms//3600000:02d}:{ms//60000%60:02d}:{ms//1000%60:02d},{ms%1000:03d}"


def main():
    M = json.load(open(os.path.join(HERE, D["rec_marks"])))
    L = {s["id"]: scene_len(s) for s in SC}
    T = 2.6  # 장면 제목 카드
    jobs, order = [], []
    broll = D.get("broll")
    jobs.append(("S1", "S1", {"broll": broll} if broll else {}, L["S1"])); order.append("S1")
    for sid, n, t, sub in (("S2", "02", "검색어 대신, <span class='o'>내 상황 한 문장</span>", "실제 운영 화면으로 보여 드립니다"),
                           ("S3", "03", "추천마다 <span class='o'>근거</span>가 붙습니다", ""),
                           ("S6", "06", "고른 다음, <span class='o'>마감</span>까지", "")):
        jobs.append((sid + "T", "T", {"n": n, "t": t, "s": sub}, T))
    jobs += [("S4", "S4", D, L["S4"]), ("S5", "S5", {}, L["S5"]), ("S6K", "K", {"img": D["kakao_img"]}, max(6, L["S6"] * 0.4)),
             ("S7", "S7", D, L["S7"]), ("S8", "S8", {**D, "end_at": max(8, L["S8"] - 9)}, L["S8"])]
    asyncio.run(record_html(jobs))
    # 실제 화면 구간
    wait = M["result"] - M["submit"]
    real_clip("S2R", [(M["home"] - 1.0, M["submit"] + 2.0, 1), (M["submit"] + 2.0, M["result"] - 0.5, (wait - 2.5) / 2.5),
                      (M["result"] - 0.5, M["expand"] - 0.3, 0.8)], L["S2"] - T, f"실제 응답 약 {round(wait)}초 · 빠르게 감기")
    real_clip("S3R", [(M["expand"] - 0.3, M["list"], 0.75)], L["S3"] - T, "조건별 판정 · 공고 원문 · 콕 점수")
    real_clip("S6R", [(M["calendar"] - 0.3, M["end"], 0.6)], L["S6"] - T - max(6, L["S6"] * 0.4), "맞춤 캘린더")
    seq = ["S1", "S2T", "S2R", "S3T", "S3R", "S4", "S5", "S6T", "S6R", "S6K", "S7", "S8"]
    lst = os.path.join(TMP, "list.txt")
    open(lst, "w").write("".join(f"file '{os.path.join(TMP, s + '.mp4')}'\n" for s in seq))
    silent = os.path.join(TMP, "video.mp4")
    sh("ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", silent)
    # 장면 시작 시각
    starts, t = {}, 0.0
    for s in SC:
        starts[s["id"]] = t; t += L[s["id"]]
    total = t
    # 자막(ASS 굽기 + SRT 따로)
    ass = ["[Script Info]", "ScriptType: v4.00+", f"PlayResX: {W}", f"PlayResY: {H}", "", "[V4+ Styles]",
           "Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, BorderStyle, Outline, Shadow, Alignment, MarginV",
           "Style: C,Noto Sans CJK KR,50,&H00FFFFFF,&H00000000,&H99000000,1,3,14,0,2,56", "", "[Events]",
           "Format: Layer, Start, End, Style, Text"]
    srt, k = [], 1
    for s in SC:
        caps, a, d = s["caps"], starts[s["id"]], L[s["id"]]
        for i, c in enumerate(caps):
            st, en = a + d * i / len(caps) + 0.3, a + d * (i + 1) / len(caps) - 0.2
            ass.append(f"Dialogue: 0,{ass_time(st)},{ass_time(en)},C,{c}")
            srt.append(f"{k}\n{srt_time(st)} --> {srt_time(en)}\n{c}\n"); k += 1
    af = os.path.join(TMP, "cap.ass"); open(af, "w", encoding="utf-8").write("\n".join(ass))
    open(os.path.join(OUT, "kokkok_ucc.srt"), "w", encoding="utf-8").write("\n".join(srt))
    # 오디오: 장면별 내레이션 + 배경음
    ins, fl, mix = [], [], []
    for s in SC:
        a = audio_for(s["id"])
        if a:
            i = sum(1 for x in ins if x == "-i"); ins += ["-i", a]
            fl.append(f"[{i+1}:a]adelay={int((starts[s['id']]+0.4)*1000)}|{int((starts[s['id']]+0.4)*1000)},volume=1.0[n{i}]"); mix.append(f"[n{i}]")
    bgm = os.path.join(HERE, "audio", "bgm.mp3")
    if os.path.exists(bgm):
        i = sum(1 for x in ins if x == "-i"); ins += ["-stream_loop", "-1", "-i", bgm]
        fl.append(f"[{i+1}:a]volume={0.10 if mix else 0.35},afade=t=in:d=1.5,afade=t=out:st={total-3:.2f}:d=3[bg]"); mix.append("[bg]")
    final = os.path.join(OUT, "kokkok_ucc.mp4")
    vf = f"ass={af}"
    if mix:
        fc = ";".join(fl) + f";{''.join(mix)}amix=inputs={len(mix)}:normalize=0,alimiter=limit=0.89:level=false,atrim=0:{total:.2f}[a]"
        sh("ffmpeg", "-v", "error", "-y", "-i", silent, *ins, "-filter_complex", fc, "-map", "0:v", "-map", "[a]",
           "-vf", vf, *ENC, "-c:a", "aac", "-b:a", "160k", "-t", f"{total:.2f}", "-movflags", "+faststart", final)
    else:
        sh("ffmpeg", "-v", "error", "-y", "-i", silent, "-vf", vf, *ENC, "-t", f"{total:.2f}", "-movflags", "+faststart", final)
    print("완성", final, f"{dur(final):.1f}초")


if __name__ == "__main__":
    main()
