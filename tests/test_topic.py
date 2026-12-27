"""python3 tests/test_topic.py  不联网"""
import pathlib, subprocess, sys, tempfile
S = pathlib.Path(__file__).resolve().parents[1] / "scripts/topic.py"
T = pathlib.Path(tempfile.mkdtemp())
ASK = T / "ask.txt"; ASK.write_text("## 上市失败\n- 上市失败原始股怎么办,钱能退吗｜360\n- 上市失败有什么后果｜百度、360\n", encoding="utf-8")
POOL = T / "pool.md"
GOOD = """# 批次
## 1 · 推荐｜公司没上成，你买的股份能退吗？
- 谁在问：员工
- 原话：「上市失败原始股怎么办，钱能退吗」360 2026-12-27
- 一句话答案：看协议里有没有回购那一条
- 切口：没上市不等于退钱
- 官方依据：某规则 https://www.hkex.com.hk/x 已打开
- 原文原句：「认购协议另有约定的，从其约定」第 3 条
- 口径：因果 对过；分母 不涉及；反方 不涉及；反例 搜过没有
- 同行：没搜到
- 拍给谁：普通人
- 归类：L4｜给 C 层｜60 秒问答
- 分数：反常4 专业4 可感5 核验4 合规4 ＝21；最低是专业4，因为 2 份文件没读
- 合规：绿灯
- 还缺：没有
"""
n = 0
def run(cmd, text=None, want=0, has="", pool=False):
    global n; n += 1
    b = T / "b.md"
    if text is not None: b.write_text(text, encoding="utf-8")
    a = [sys.executable, str(S), cmd, str(b)] + (["--ask", str(ASK)] if cmd == "check" else []) + (["--pool", str(POOL)] if pool or cmd == "save" else [])
    r = subprocess.run(a, capture_output=True, text=True)
    assert r.returncode == want and has in r.stdout, (n, r.returncode, r.stdout, r.stderr)
run("check", GOOD)
run("check", GOOD.replace("钱能退吗」", "能不能退钱」"), 1, "找不到")                 # 编的原话
run("check", GOOD.replace("」360", "」百度"), 1, "只在 360")                          # 平台写错
run("check", GOOD.replace("原话：「上市失败原始股怎么办，钱能退吗」360 2026-12-27", "原话：没找到有人问（百度、360 都查了）"))
run("check", GOOD.replace("原话：「上市失败原始股怎么办，钱能退吗」360 2026-12-27", "原话：用户说的「有人问我能不能退」"))
run("check", GOOD.replace("＝21", "＝22"), 1, "应是 21")
run("check", GOOD.replace("合规4 ＝21", "合规3 ＝20"), 1, "不够线")
run("check", GOOD.replace("推荐｜", "备选｜").replace("合规4 ＝21", "合规3 ＝20"))
run("check", GOOD.replace("已打开", "没打开"), 1, "已打开")
run("check", GOOD.replace("- 同行：没搜到\n", ""), 1, "同行")
run("check", GOOD.replace("- 还缺：没有", "- 还缺："), 1, "还缺")
run("check", GOOD.replace("能退吗？", "还会涨吗"), 0, "会涨")
run("check", "## 4 · 备选｜老板能不能套现\n- 谁在问：普通人\n- 原话：没找到有人问\n- 切口：锁定\n- 还缺：没核\n")
run("check", GOOD.replace("看协议里有没有回购那一条", "待核"), 1, "没核完")
B2 = GOOD.replace("# 批次\n", "").replace("## 1", "## 2").replace("公司没上成，你买的股份能退吗？", "老板最怕被问什么？")
run("check", GOOD + B2)
run("check", GOOD + B2.replace("拍给谁：普通人", "拍给谁：老板"), 1, "同一类人")
run("check", GOOD.replace("公司没上成", "递表没成"), 0, "外行看不懂")
run("check", GOOD.replace("「认购协议另有约定的，从其约定」", "见原文"), 1, "照抄")
run("check", GOOD.replace("；反例 搜过没有", ""), 1, "还差：反例")
run("check", GOOD.replace("没上市不等于退钱", "从来没有公司退过"), 0, "反例再留")
run("check", GOOD.replace("没上市不等于退钱", "首次公开发行没成"), 0, "看一眼 0")
run("check", "随便写的", 2)
run("save", GOOD, 0, "加了 1"); run("save", None, 0, "跳过同名 1")
assert "| 21 | 候选" in POOL.read_text(encoding="utf-8")
run("check", GOOD.replace("公司没上成，", "没上成，"), 0, "选题池", pool=True)
old = POOL.read_text(encoding="utf-8")
POOL.write_text(old + "| 2026-12-01 | 离职了股份归谁 | 无 | L4 | 20 | 选中 | HK-01 |\n| 2026-12-02 | 没选的 | 无 | L4 | 20 | 候选 | HK-04 |\n", encoding="utf-8")
run("check", GOOD + "- 老问题：HK-01\n", 0, "老问题 HK-01 做过", pool=True)
run("save", GOOD.replace("公司没上成", "上市黄了") + "- 老问题：HK-03 原始股\n", 0, "加了 1")
assert "| 候选 | HK-03 原始股 |" in POOL.read_text(encoding="utf-8")
print("通过", n)

import json, re
root = S.parents[1]; bank = json.loads((root / "references/evergreen.json").read_text(encoding="utf-8")); q = (root / "references/questions.md").read_text(encoding="utf-8")
assert len({x["id"] for x in bank["items"]}) == len(bank["items"]) == 22
for x in bank["items"]:
    assert all(f"- {s}｜" in q for s in x["said"]), x["id"]          # 原话必须真查到过
    assert x["hooks"] and all(re.compile(h) for h in x["hooks"]) and x["look"] and x["angle"]
def hook(text, *more):
    f = T / "m.txt"; f.write_text(text, encoding="utf-8")
    r = subprocess.run([sys.executable, str(S), "hook", str(f), *more], capture_output=True, text=True); return r.returncode, r.stdout
c, o = hook("## 公示\n- 离职人员持股｜13｜12%\n- 2026-12-11｜Paper on GEM Integration into Main Board｜https://x/delisting\n- 没取全：最早只到", "--pool", str(POOL))
assert c == 0 and "HK-01" in o and "离职了股份归谁" in o and "HK-06" in o and "没取全，没碰上" in o, o
assert "HK-04 公司上市了，员工的股票为什么不能马上卖；" in o   # 只是候选，不算做过
assert "没给选题池" in hook("- 分红｜6｜6%")[1] and hook("# 空的\n- 取不到（断网）")[0] == 2 and hook("x", "--pool", str(T))[0] == 2
print("老问题库 通过")

sys.path.insert(0, str(S.parent)); import topic as P, datetime as dt, contextlib, io
def due(done=None):
    b = io.StringIO()
    with contextlib.redirect_stdout(b): c = P.due(done)
    return c, b.getvalue()
src = P.UPDATE.read_text(encoding="utf-8"); P.UPDATE = T / "update.md"   # 只动副本
assert len(P.DUE_ROW.findall(src)) == 5
day = lambda n: str(dt.date.today() - dt.timedelta(days=n))
P.UPDATE.write_text(re.sub(r"20\d\d-\d\d-\d\d", day(30), src), encoding="utf-8")
c, o = due(); assert c == 1 and "1 样到期" in o and "近半年已知的变化" in o, o
assert due("近半年已知的变化")[0] == 0 and due()[0] == 0 and P.UPDATE.read_text(encoding="utf-8").count(str(dt.date.today())) == 1
assert due("乱写")[0] == 2
P.UPDATE.write_text("空的", encoding="utf-8"); assert due()[0] == 2
print("更新表 通过")

sys.path.insert(0, str(S.parent)); import count_csrc as C
got, said = C.parse(["共对3家企业出具", "甲公司", "请你公司补充说明以下事项，请律师核查：", "一、代持", "乙公司  请你公司补充说明以下事项，请律师核查：", "二、分红", "丙公司", "请你公司补充说明以下事项，请律师核查：", "三、对赌"])
assert said == 3 and got == {"甲公司": "一、代持", "乙公司": "二、分红", "丙公司": "三、对赌"}, got
print("数公示 通过")

import weekly as W
drop = lambda x: bool(W.NOISE.search(x) and not W.KEEP.search(x))
assert not drop("Report on Initial Public Offering Applications, Delisting and Suspensions (November 2026)")
assert drop("HKEX Launches Advanced Manufacturing Index") and drop("Exchange Cancels the Listing of X")
print("动态过滤 通过")
