"""콕콕 실제 구동 화면 녹화 (Playwright, 1920x1080).
결과: /home/claude/ucc_rec/raw/*.webm + marks.json(구간 시각)
"""
import asyncio, json, time
from playwright.async_api import async_playwright

URL = "https://kokkok.gwon.run/"
Q = "조선대 컴공 4학년이고 광주 살아요. 장학금이랑 IT 공모전 찾아 줘."
marks = {}
T0 = None


def mark(k):
    marks[k] = round(time.time() - T0, 2)
    print(k, marks[k], flush=True)


async def smooth_scroll(page, dy, steps=40, delay=25):
    for _ in range(steps):
        await page.mouse.wheel(0, dy / steps)
        await page.wait_for_timeout(delay)


async def main():
    global T0
    async with async_playwright() as p:
        b = await p.chromium.launch()
        ctx = await b.new_context(viewport={"width": 1366, "height": 768}, device_scale_factor=1.4,
                                  record_video_dir="/home/claude/ucc_rec/raw3",
                                  record_video_size={"width": 1920, "height": 1080},
                                  locale="ko-KR")
        page = await ctx.new_page()
        T0 = time.time()
        await page.goto(URL, wait_until="networkidle")
        await page.wait_for_timeout(2500)
        mark("home")
        box = page.locator("textarea").first
        await box.click()
        await page.wait_for_timeout(600)
        mark("type_start")
        await box.type(Q, delay=90)
        await page.wait_for_timeout(800)
        mark("submit")
        await page.keyboard.press("Enter")
        # 실제 응답 대기(편집에서 압축)
        await page.get_by_text("바로 낼 수 있는 곳").first.wait_for(timeout=150000)
        mark("result")
        await page.wait_for_timeout(3500)
        # 첫 카드 펼치기
        mark("expand")
        await page.get_by_text("대학생 청소년 AI 교육지원장학금").first.click()
        await page.wait_for_timeout(1000)
        await smooth_scroll(page, 420)
        await page.wait_for_timeout(4000)
        mark("evidence")
        await smooth_scroll(page, 700, steps=60)
        await page.wait_for_timeout(3000)
        mark("list")
        # 맞춤 캘린더
        await page.goto(URL + "calendar?preset=A", wait_until="networkidle")
        await page.wait_for_timeout(3500)
        mark("calendar")
        await smooth_scroll(page, 500, steps=50)
        await page.wait_for_timeout(3000)
        mark("end")
        await ctx.close()
        await b.close()
    json.dump(marks, open("/home/claude/ucc_rec/marks.json", "w"), ensure_ascii=False)


asyncio.run(main())
