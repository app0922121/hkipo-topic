#!/usr/bin/env python3
"""选题脚本：只做确定的事，选哪条由人定。
  topic.py ask 词1 词2 …  [--deep] [--out 文件]   查百度、360、B站的搜索联想词（真人搜法的线索，不是搜索量）；--deep 拿查到的问句再追一层
  topic.py check 批次.md --ask 文件 [--pool 选题池.md]   查卡片缺项、算分、原话是否真查到过、和旧题撞不撞
  topic.py hook 文件 [文件 …] [--pool 选题池.md]   拿 weekly.py、count_csrc.py 存下的输出，对老问题库，看哪个老问题有了新材料
  topic.py save 批次.md --pool 选题池.md    把这批题追加进选题池（同名的跳过）
  topic.py due [--done 资料名]             哪些资料到期该更新；更新完记成今天
退出码：0 正常；1 有必须改的，或有资料到期；2 没查成（全部来源取不到，或文件读不了），不能当作通过。
词会发给这三个网站：只查通用词，不带公司名、客户名、项目信息。"""
import argparse, datetime as dt, json, pathlib, re, sys, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor

SITES = {
    "百度": ("https://suggestion.baidu.com/su?action=opensearch&ie=utf-8&oe=utf-8&wd=", lambda j: j[1]),
    "360": ("https://sug.so.360.cn/suggest?encodein=utf-8&encodeout=utf-8&format=json&word=",
            lambda j: [x["word"] for x in j.get("result") or []]),
    "B站": ("https://s.search.bilibili.com/main/suggest?term=",
           lambda j: [x["value"] for x in (j.get("result") or {}).get("tag") or []]),
}
FIELDS = ["谁在问", "原话", "一句话答案", "切口", "官方依据", "原文原句", "口径", "同行", "拍给谁", "归类", "分数", "合规", "还缺"]
SHORT = ["谁在问", "原话", "切口", "还缺"]  # 备选只要这四格
WHO = ["老板", "普通人"]
HARD = ["递表", "聆讯", "私有化", "红筹", "基石", "招股章程", "持股平台", "控股股东", "行权", "募资", "配售", "协议安排", "董监高", "GEM", "18A", "18C"]
DIMS = ["反常", "专业", "可感", "核验", "合规"]
RED = ["会涨", "能涨", "值得买", "值得打", "抄底", "稳赚", "稳过", "包过", "放水", "收紧", "叫停", "避税", "代持", "绕开监管", "绕过监管",
       "我们所", "本所", "我所", "我的客户", "我们客户", "在办"]

QUESTION = re.compile("吗|怎么|为什么|为何|多久|多少|能不能|会不会|哪|如何|有什么|后果|怎样")


# ---------- 老问题库：新材料碰上了哪个老问题 ----------
BANK = pathlib.Path(__file__).resolve().parent.parent / "references" / "evergreen.json"
ABSOLUTE = re.compile("首个|首次(?!公开)|第一[个家次]|唯一|没有?人|从来没|从未|史上|一[家个例]都没|全都|所有(?!权|人|者)")


# ---------- 资料更新表 ----------
UPDATE = BANK.with_name("update.md")
DUE_ROW = re.compile(r"(?m)^\| ([^|\n]+?) \| (20\d\d-\d\d-\d\d) \| (\d+) \| (.+) \|$")


def overdue():
    """返回 [(资料, 上次核对, 过了几天, 几天一次, 怎么更新)]，只列到期的"""
    out = []
    for name, day, every, how in DUE_ROW.findall(UPDATE.read_text(encoding="utf-8")):
        age = (dt.date.today() - dt.date.fromisoformat(day)).days
        if age >= int(every):
            out.append((name, day, age, int(every), how))
    return out


def due(done):
    text = UPDATE.read_text(encoding="utf-8")
    names = [r[0] for r in DUE_ROW.findall(text)]
    if not names:
        print("没查成：更新表里一行都没认出来")
        return 2
    if done:
        if done not in names:
            print("没查成：表里没有这一项。可以写：" + "、".join(names))
            return 2
        UPDATE.write_text(re.sub(rf"(?m)^(\| {re.escape(done)} \| )20\d\d-\d\d-\d\d", rf"\g<1>{dt.date.today()}", text), encoding="utf-8")
        print(f"已记：{done}，{dt.date.today()} 核对过")
        return 0
    rows = overdue()
    for name, day, age, every, how in rows:
        print(f"- 到期｜{name}：上次 {day}，过了 {age} 天（{every} 天一次）。更新办法：{how}")
    print(f"{len(names)} 样资料，{len(rows)} 样到期")
    return 1 if rows else 0


def materials(text):
    """把取材命令的输出拆成 [(材料名, 一行原文)]。「## 日期｜标题」管它下面的行，「- 日期｜标题｜链接」自成一份"""
    name, out = "", []
    for l in text.splitlines():
        own = re.match(r"- (20\d\d-\d\d-\d\d｜[^｜]+)", l)
        if l.startswith("## "):
            name = l[3:].strip() if re.match(r"## 20\d\d-", l) else ""
        elif l.startswith("- ") and not re.match("- (取不到|没取全|没读成|没查成|另有|其余|还有)", l):
            body = l[2:].split("｜http")[0].strip()
            if name and not own:  # 去掉 mine 加的条款分类名，只对公告原文
                body = re.sub(r"^[\w＋]{2,30}：", "", body)
            out.append((own[1] if own else name or body, body))
    return out


def match_bank(text, bank):
    """返回 [(老问题, {材料名: 命中处的上下文})]，碰上的材料少的在前：人人都有的条款不稀奇"""
    rows, res = materials(text), []
    for x in bank["items"]:
        pat, got = re.compile("|".join(x["hooks"]), re.I), {}
        for name, l in rows:
            m = pat.search(l)
            if m and name not in got:
                got[name] = l[max(0, m.start() - 30):m.end() + 50]
        res.append((x, got))
    return sorted(res, key=lambda r: (not r[1], len(r[1])))


def hook(files, done, where):
    """done(编号) 返回做过的记录或空"""
    bank, text = json.loads(BANK.read_text(encoding="utf-8")), "\n".join(pathlib.Path(f).expanduser().read_text(encoding="utf-8-sig") for f in files)
    if not materials(text):
        print("没查成：文件里一条材料都没有，先存好取材命令的输出")
        return 2
    res = match_bank(text, bank)
    print("# 老问题碰上的新材料｜按字样对的，会误报；打开原文，看它是不是真给了新答案")
    for x, got in res:
        if not got:
            continue
        print(f"\n## {x['id']} · {x['who']}｜{x['q']}")
        print("- 有人这么搜：" + ("、".join(f"「{s}」" for s in x["said"]) or "没查到"))
        print(f"- 方向：{x['angle']}｜{where[1]}：{x[where[0]]}")
        if done(x["id"]):
            print(f"- 做过：{done(x['id'])}。没有新答案就别重做")
        print(f"- 碰上 {len(got)} 份：")
        for name, l in list(got.items())[:3]:
            print(f"  - {name[:150]}" + ("" if l.strip() in name else f"：…{l}…"))
    cold = [f"{x['id']} {x['q']}" + ("（做过）" if done(x["id"]) else "") for x, got in res if not got]
    print("\n# 这次没碰上的：" + ("；".join(cold) or "无"))
    if re.search("(?m)^- (取不到|没取全|没读成|没查成)|」取不到", text):
        print("# 注意：取材时有来源没取全，没碰上不等于没有新消息")
    if overdue():
        print("# 注意：有资料到期没更新：" + "、".join(r[0] for r in overdue()) + "。先跑 due")
    return 0


def norm(s):
    return re.sub(r"[\s\W_]+", "", s).lower()


def fetch(job):
    word, site = job
    url, pick = SITES[site]
    try:
        req = urllib.request.Request(url + urllib.parse.quote(word), headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=12) as r:
            return word, site, [str(x).strip() for x in pick(json.loads(r.read().decode("utf-8")))], None
    except Exception as e:  # 打不开、改版都要明说，不当成没人搜
        return word, site, [], f"{type(e).__name__}: {str(e)[:60]}"


def look(words):
    with ThreadPoolExecutor(4) as ex:
        return list(ex.map(fetch, [(w, s) for w in words for s in SITES]))


def ask(a):
    res = look(dict.fromkeys(a.words))
    if a.deep:  # 只追问句，最多 20 条；追多了 B站会拒绝访问
        have = {norm(w) for w in a.words}
        more = {norm(x): x for *_, items, _ in res for x in items if QUESTION.search(x) and norm(x) not in have}
        step = max(1, -(-len(more) // 20))
        deeper = list(more.values())[::step]
        res += look(deeper)
        a.words = list(a.words) + deeper
    lines = [f"# 搜索联想词 {dt.date.today()}（说明有人这么搜；不是搜索量，排序也不代表热度）"]
    for w in dict.fromkeys(a.words):
        got = {}
        for word, site, items, _ in res:
            if word == w:
                for x in items:
                    got.setdefault(norm(x), [x, []])[1].append(site)
        lines.append(f"\n## {w}")
        for x, sites in sorted(got.values(), key=lambda v: -len(set(v[1]))):
            lines.append(f"- {x}｜{'、'.join(dict.fromkeys(sites))}")
        if not got:
            lines.append("- 没有联想词（换个说法再查；不等于没人关心）")
        for word, site, _, err in res:
            if word == w and err:
                lines.append(f"- 取不到 {site}：{err}")
    text = "\n".join(lines) + "\n"
    print(text)
    if a.out:
        p = pathlib.Path(a.out).expanduser()
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as f:
            f.write(text)
    return 2 if all(e for *_, e in res) else 0


def cards(text):
    """每张卡以「## 编号 · 推荐｜题目」或「## 编号 · 备选｜题目」开头"""
    out = []
    for block in re.split(r"(?m)^## ", text)[1:]:
        head, _, body = block.partition("\n")
        m = re.match(r"(\d+)\s*[·.]\s*(推荐|备选)\s*[｜|]\s*(.+)", head.strip())
        if m:
            f = {k.strip(): v.strip() for k, v in re.findall(r"(?m)^- ([^：:\n]+)[：:][ \t]*(.*)$", body)}
            out.append((int(m[1]), m[2], m[3].strip(), f))
    return out


def pool_rows(path):
    p = pathlib.Path(path).expanduser()
    if not p.exists():
        return []
    rows = [[c.strip() for c in l.strip().strip("|").split("|")] for l in p.read_text(encoding="utf-8").splitlines() if l.startswith("| 20")]
    return [r for r in rows if len(r) >= 2]


def near(a, b):
    g = lambda s: {norm(s)[i:i + 2] for i in range(len(norm(s)) - 1)}
    x, y = g(a), g(b)
    return len(x & y) / min(len(x), len(y)) if x and y else 0


def check(a):
    cs = cards(pathlib.Path(a.batch).expanduser().read_text(encoding="utf-8"))
    if not cs:
        print("没认出任何卡片，标题要写成「## 1 · 推荐｜题目」")
        return 2
    asked = {}
    for f in a.ask or []:
        for x, s in re.findall(r"(?m)^- (.+?)｜(.+)$", pathlib.Path(f).expanduser().read_text(encoding="utf-8")):
            asked.setdefault(norm(x), set()).update(s.split("、"))
    old, bad, warn = pool_rows(a.pool) if a.pool else [], [], []
    for i, (n, kind, title, f) in enumerate(cs):
        tag = f"第 {n} 条"
        miss = [k for k in (FIELDS if kind == "推荐" else SHORT) if not f.get(k)]
        if miss:
            bad.append(f"{tag} 缺：{'、'.join(miss)}（没有就写「没有」和原因）")
        q = f.get("原话", "")
        said = [s for s in SITES if s in q]
        if said and "没" not in q[:4]:
            quotes = re.findall(r"「(.+?)」", q)
            if not quotes:
                bad.append(f"{tag} 原话没有用「」引出来")
            for x in quotes:
                if norm(x) not in asked:
                    bad.append(f"{tag} 原话「{x}」在联想词记录里找不到，不能说是搜来的")
                elif not set(said) <= asked[norm(x)] and len(quotes) == 1:
                    bad.append(f"{tag} 原话「{x}」只在 {'、'.join(sorted(asked[norm(x)]))} 查到")
        s = f.get("分数", "")
        got = {d: re.search(d + r"\D{0,3}([1-5])(?!\d)", s) for d in DIMS}
        total = re.search(r"[=＝合计]\s*(\d+)", s)
        if kind == "备选" and not s:
            pass
        elif not all(got.values()) or not total:
            bad.append(f"{tag} 分数要写成「反常4 专业4 可感4 核验4 合规5 ＝21」")
        else:
            v = {d: int(m[1]) for d, m in got.items()}
            if sum(v.values()) != int(total[1]):
                bad.append(f"{tag} 分加错了，应是 {sum(v.values())}")
            if kind == "推荐" and (sum(v.values()) < 18 or v["合规"] < 4):
                bad.append(f"{tag} 不够线（要 ≥18 且合规 ≥4），不能推荐")
        src = f.get("官方依据", "")
        if kind == "推荐" and not ("已打开" in src and re.search(r"https?://", src)):
            bad.append(f"{tag} 推荐的题要写官方链接和「已打开」")
        if kind == "推荐" and f.get("原文原句") and not re.search("「.{6,}」", f["原文原句"]):
            bad.append(f"{tag} 原文原句要用「」照抄一句官方原文")
        lack = [k for k in ("因果", "分母", "反方", "反例") if k not in f.get("口径", "")]
        if kind == "推荐" and f.get("口径") and lack:
            bad.append(f"{tag} 口径四样要逐样写，还差：{'、'.join(lack)}（用不上写「不涉及」）")
        absolute = ABSOLUTE.findall(title + f.get("一句话答案", "") + f.get("切口", ""))
        if absolute:
            warn.append(f"{tag} 有「{'、'.join(dict.fromkeys(absolute))}」这种说满的话，专门找一次反例再留")
        if kind == "推荐" and re.search("待核|待查|未核|不确定", f.get("一句话答案", "")):
            bad.append(f"{tag} 答案还没核完，不能推荐")
        hit = [w for w in RED if w in title + f.get("一句话答案", "") + f.get("切口", "")]
        if hit:
            warn.append(f"{tag} 出现「{'、'.join(hit)}」，对照 gates.md 红线看是不是越界")
        jargon = [w for w in HARD if w in title]
        if kind == "推荐" and jargon:
            warn.append(f"{tag} 题目里有「{'、'.join(jargon)}」，外行看不懂，能换就换")
        for r in old:
            if near(title, r[1]) >= 0.6:
                warn.append(f"{tag} 和选题池里的「{r[1]}」很像（{r[0]}，{r[5] if len(r) > 5 else '状态不明'}）")
        for r in old:
            eg = f.get("老问题", "")[:5]
            if re.fullmatch(r"HK-\d\d", eg) and len(r) > 6 and eg in r[6] and r[5][:2] in ("选中", "已发"):
                warn.append(f"{tag} 老问题 {eg} 做过：「{r[1]}」（{r[0]}），这次要有新答案")
        for m, _, t2, _ in cs[:i]:
            if near(title, t2) >= 0.6:
                warn.append(f"{tag} 和第 {m} 条很像")
    who = {next((x for x in WHO if f.get("拍给谁", "").startswith(x)), "没写清") for _, k, _, f in cs if k == "推荐"}
    if len(who) > 1 or "没写清" in who:
        bad.append(f"推荐的几条要拍给同一类人，写「老板」或「普通人」；现在是：{'、'.join(sorted(who))}")
    for x in bad:
        print("必须改 " + x)
    for x in warn:
        print("看一眼 " + x)
    print(f"共 {len(cs)} 条，推荐 {sum(k == '推荐' for _, k, _, _ in cs)} 条；必须改 {len(bad)}，看一眼 {len(warn)}。"
          "只查了格式、算术和原话出处；红线和好不好看要人判断。")
    return 1 if bad else 0


def save(a):
    cs = cards(pathlib.Path(a.batch).expanduser().read_text(encoding="utf-8"))
    if not cs:
        print("没认出任何卡片，没有写入")
        return 2
    p = pathlib.Path(a.pool).expanduser()
    have = {norm(r[1]) for r in pool_rows(p)}
    p.parent.mkdir(parents=True, exist_ok=True)
    new = "" if p.exists() else "# 选题池\n\n状态：候选 / 选中 / 已发 / 弃用（写原因）\n\n| 日期 | 题目 | 原话 | 归类 | 分数 | 状态 | 备注 |\n|---|---|---|---|---|---|---|\n"
    added, cell = 0, lambda s: s.replace("|", "｜")
    for _, _, t, f in cs:
        if norm(t) not in have:
            total = re.findall(r"[=＝合计]\s*(\d+)", f.get("分数", "")) or ["?"]
            new += "| " + " | ".join([str(dt.date.today()), cell(t), cell(f.get("原话", "")), cell(f.get("归类", "")), total[0], "候选", cell(f.get("老问题", ""))]) + " |\n"
            added += 1
    with p.open("a", encoding="utf-8") as fh:
        fh.write(new)
    print(f"加了 {added} 条，跳过同名 {len(cs) - added} 条：{p}")
    return 0


def hook_cmd(a):
    rows = [r for r in pool_rows(a.pool) if len(r) > 6 and r[5][:2] in ("选中", "已发")] if a.pool else []
    code = hook(a.files, lambda i: "；".join(f"{r[0]}「{r[1]}」" for r in rows if i in r[6]), ("look", "重开"))
    if not a.pool and not code:
        print("# 没给选题池，没查哪些做过")
    return code


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("ask"); p.add_argument("words", nargs="+"); p.add_argument("--deep", action="store_true"); p.add_argument("--out")
    p = sp.add_parser("check"); p.add_argument("batch"); p.add_argument("--ask", action="append"); p.add_argument("--pool")
    p = sp.add_parser("save"); p.add_argument("batch"); p.add_argument("--pool", required=True)
    p = sp.add_parser("hook"); p.add_argument("files", nargs="+"); p.add_argument("--pool")
    p = sp.add_parser("due"); p.add_argument("--done")
    a = ap.parse_args()
    try:
        sys.exit({"ask": ask, "check": check, "save": save, "hook": hook_cmd, "due": lambda a: due(a.done)}[a.cmd](a))
    except (OSError, UnicodeDecodeError) as e:
        print(f"文件读不了：{e}")
        sys.exit(2)
