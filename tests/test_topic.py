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
run("check", "随便写的", 2)
run("save", GOOD, 0, "加了 1"); run("save", None, 0, "跳过同名 1")
assert "| 21 | 候选" in POOL.read_text(encoding="utf-8")
run("check", GOOD.replace("公司没上成，", "没上成，"), 0, "选题池", pool=True)
print("通过", n)

sys.path.insert(0, str(S.parent)); import count_csrc as C
got, said = C.parse(["共对3家企业出具", "甲公司", "请你公司补充说明以下事项，请律师核查：", "一、代持", "乙公司  请你公司补充说明以下事项，请律师核查：", "二、分红", "丙公司", "请你公司补充说明以下事项，请律师核查：", "三、对赌"])
assert said == 3 and got == {"甲公司": "一、代持", "乙公司": "二、分红", "丙公司": "三、对赌"}, got
print("数公示 通过")

import weekly as W
drop = lambda x: bool(W.NOISE.search(x) and not W.KEEP.search(x))
assert not drop("Report on Initial Public Offering Applications, Delisting and Suspensions (November 2026)")
assert drop("HKEX Launches Advanced Manufacturing Index") and drop("Exchange Cancels the Listing of X")
print("动态过滤 通过")
