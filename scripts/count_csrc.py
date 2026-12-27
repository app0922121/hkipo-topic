#!/usr/bin/env python3
"""数一数：中国证监会公示的境外上市备案补充材料要求里，有多少家公司被问到某件事。
  count_csrc.py [--weeks 26]              按内置的事项数
  count_csrc.py --weeks 26 --word 抽逃出资 --word 分红    另外数自己想看的词；几种写法算一件事就用竖线连：--word '1元|一元|零对价'
  count_csrc.py --show 代持               列出问法原句（写事项名或字样都行），本公司名换成「某公司」
按公司数，不按次数；同一家出现在几期里只算一家。被问到不等于有问题。
退出码：0 数全了；1 有期数打不开或和官方写的家数对不上；2 没查成。"""
import argparse, collections, datetime as dt, html, io, re, subprocess, sys, tempfile, urllib.parse, urllib.request, zipfile
from concurrent.futures import ThreadPoolExecutor

BASE = "https://www.csrc.gov.cn"
LIST = BASE + "/csrc/c100098/common_list.shtml"
ITEMS = {  # 说法：匹配的字样
    "股权代持": "代持", "离职人员持股": "离职", "员工持股、股权激励": "员工持股|股权激励|持股平台|期权", "增资转让的价格": "(?:增资|转让|入股|股权变动)[^。；\\n]{0,40}(?:定价|价格|作价)|(?:入股价格|作价依据)",
    "实缴、出资瑕疵": "实缴|出资瑕疵|抽逃", "对赌、回购、特殊权利": "对赌|回购|特殊权利|优先权", "实际控制人": "实际控制人|实控人|控制权",
    "外商投资、负面清单": "外商投资|负面清单|外资准入", "境外投资、外汇登记": "境外投资|外汇", "数据和个人信息": "个人信息|数据安全|用户信息|数据",
    "募集资金用途": "募集资金|募投", "诉讼、仲裁、处罚": "诉讼|仲裁|处罚", "全流通": "全流通", "业务资质": "资质|许可",
    "分红": "分红|利润分配|股息|派息|股利", "突击入股、新增股东": "新增股东|突击入股|12个月内新增|十二个月内新增", "利益输送": "利益输送",
}


def any_of(w):
    return "|".join(re.escape(x) for x in w.split("|") if x)


def get(u):
    u = urllib.parse.quote(u, safe=":/%?=&")
    with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=40) as r:
        return r.read()


def parse(lines):
    """返回 {公司: 问题全文} 和官方写的家数。公司名是「请你公司补充说明」前面那一行"""
    said = re.search(r"共对\s*(\d+)\s*家", "".join(lines))
    lines = [l.strip() for l in lines if l.strip()]
    out, name = {}, None
    for i, l in enumerate(lines):
        m = re.match(r"(.{0,30}?)\s*请(?:你|贵)公司.{0,12}(?:补充|说明).{0,60}律师", l)
        if m and i:
            if not m[1] and name:  # 前一行是公司名，刚才被当成上一家的正文，拿出来
                out[name].pop()
            name = m[1].strip() or lines[i - 1]
            out[name] = []
        elif name:
            out[name].append(l)
    out = {k: "\n".join(v) for k, v in out.items()}
    return out, int(said[1]) if said else None


def issue(row):
    url = row[2]
    try:
        page = get(url).decode("utf-8", "ignore")
        a = re.search(r'href="([^"]+\.(?:docx|wps|doc))"', page)
        if not a:
            return row, {}, None, "没找到能读的附件"
        raw = get(urllib.parse.urljoin(url, html.unescape(a[1])))
        if raw[:2] != b"PK":  # 老格式，用 macOS 自带的 textutil 转；别的系统会报没读到
            with tempfile.NamedTemporaryFile(suffix=".doc") as f:
                f.write(raw)
                f.flush()
                t = subprocess.run(["textutil", "-convert", "txt", "-stdout", f.name], capture_output=True, timeout=30).stdout
            ps = t.decode("utf-8", "ignore").splitlines()
        else:
            x = zipfile.ZipFile(io.BytesIO(raw)).read("word/document.xml").decode("utf-8")
            x = re.sub(r"<w:br[ /][^>]*>|</w:p>", "<w:t>\n</w:t>", x)  # 有的公司名藏在段内换行里
            ps = html.unescape("".join(re.findall(r"<w:t(?: [^>]*)?>([^<]*)</w:t>", x))).splitlines()
        got, said = parse(ps)
        return row, got, said, None if said == len(got) else f"官方写 {said} 家，这里数到 {len(got)} 家"
    except Exception as e:
        return row, {}, None, f"{type(e).__name__}: {str(e)[:60]}"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--weeks", type=int, default=26)
    ap.add_argument("--word", action="append", default=[])
    ap.add_argument("--show")
    a = ap.parse_args()
    since, rows = dt.date.today() - dt.timedelta(weeks=a.weeks), []
    try:
        page = get(LIST).decode("utf-8", "ignore")
    except Exception as e:
        print(f"列表页打不开：{e}")
        return 2
    days = []
    for href, t in re.findall(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', page, re.S):
        t = re.sub(r"\s+|<[^>]+>", "", t)
        ds = re.findall(r"(20\d\d)年(\d+)月(\d+)日", t)
        if "补充材料要求" in t and ds:
            d = dt.date(*map(int, ds[-1]))
            days.append(d)
            if d >= since and urllib.parse.urljoin(BASE, href) not in [r[2] for r in rows]:
                rows.append((d, t, urllib.parse.urljoin(BASE, href), dt.date(*map(int, ds[0]))))
    if not rows:
        print("没认出任何一期，可能页面改版")
        return 2
    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(issue, rows))
    firms, seen = {}, {}
    for row, got, _, _ in res:
        for k, v in got.items():
            seen.setdefault(k, []).append((row[0], row[2], v))
            firms[k] = firms.get(k, "") + "\n" + v
    bad = [(r[1], e) for r, _, _, e in res if e]
    if not firms:
        print("附件一份都没读出来")
        return 2
    print(f"{min(r[3] for r in rows)} 至 {max(r[0] for r in rows)}，{len(rows)} 期，{len(firms)} 家公司（去掉重复）")
    if min(days) > since:
        print(f"注意：列表页最早只到 {min(days)}，更早的没数")
    for t, e in bad:
        print(f"对不上：{t}：{e}")
    if a.show:
        pat, shown = ITEMS.get(a.show, any_of(a.show)), 0
        hit = {k: v for k, v in firms.items() if re.search(pat, v)}
        print(f"「{a.show}」：{len(hit)} 家被问到，每家列一句，最多 15 家")
        for k in list(hit)[:15]:
            d, url, v = next(x for x in seen[k] if re.search(pat, x[2]))
            m = re.search(pat, v)
            print(f"- [{d} {url}] " + v[max(v.rfind("\n", 0, m.start()), v.rfind("。", 0, m.start())) + 1:m.end() + 80].split("\n")[0].replace(k, "某公司").strip())
        print("\n只遮了本公司名，原句里还有关联公司、人名，用之前自己去掉。")
        return 1 if bad else 0
    cnt = collections.Counter({n: sum(bool(re.search(p, v)) for v in firms.values()) for n, p in {**ITEMS, **{w: any_of(w) for w in a.word}}.items()})
    print("\n被问到的事项｜家数｜占比")
    for n, c in cnt.most_common():
        print(f"- {n}｜{c}｜{c / len(firms):.0%}")
    print(f"\n按字样数的，换个说法就会漏（分红也写成「派付股息」），写稿前打开原文抽查、换几个词再数一遍。被问到不等于有问题；不点公司名。来源：{LIST}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
