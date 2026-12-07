"""가상 프로필 1,200명으로 엔진 전체를 돌려 예외가 하나도 없는지 확인한다(빈칸·이상한 값 섞음, 시드 고정).
사용: python tools/persona_fuzz.py  →  '가상 프로필 1200명 · 예외 0건'"""
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import engine  # noqa: E402
import schools  # noqa: E402


def run(n: int = 1200, seed: int = 7) -> int:
    rnd = random.Random(seed)
    regs = ["서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종", "경기", "강원", "충북", "충남", "전북", "전남",
            "경북", "경남", "제주", None, "", "화성"]
    sts = ["재학", "휴학", "졸업예정", "졸업", "수료", "고졸", "대학원생", None, "몰라"]
    sch = list(schools.BY_NAME) + [None, "", "없는대학교"]
    err = 0
    for _ in range(n):
        p = {"residence": rnd.choice(regs), "school": rnd.choice(sch), "status": rnd.choice(sts),
             "grade": rnd.choice([0, 1, 2, 3, 4, 5, None]), "age": rnd.choice([0, 17, 19, 22, 25, 29, 34, 35, 39, 40, None]),
             "major": rnd.choice(["컴퓨터공학", "화학부", "경영학", "간호학과", "", None]),
             "gpa": rnd.choice([None, 0, 2.5, 3.5, 4.5, 9]), "unemployed": rnd.choice([True, False, None]),
             "interests": rnd.sample(["AI", "금융", "디자인", "글쓰기", "환경", "창업"], rnd.randint(0, 3))}
        if rnd.random() < 0.5:  # 선택 항목(외국인·장애·병역·과정·4.3 만점)도 섞는다
            p.update({"foreigner": rnd.choice([True, False, None, "네"]), "disabled": rnd.choice([True, False, None, "x"]),
                      "military": rnd.choice(["복무중", "전역", "미필", "면제", None, 3]),
                      "education": rnd.choice(["대학원", "고졸", None, ""]), "gpa_scale": rnd.choice([4.3, 4.5, None, "abc"]),
                      "wants": rnd.choice([None, ["장학금"], ["인턴", "공모전"], "취업, 생활비", 3, [None, {}]]),
                      "licenses": rnd.choice([None, ["방사선사"], "간호사", 5]), "veteran": rnd.choice([True, None, "x"])})
        try:
            rp = engine.resolve_profile(p)
            engine.recommend(rp)
            for o in rnd.sample(engine.OPPS, 10):
                engine.check(o, rp)
        except Exception:  # noqa: BLE001
            err += 1
    return err


if __name__ == "__main__":
    e = run()
    print(f"가상 프로필 1200명 · 예외 {e}건")
    sys.exit(1 if e else 0)
