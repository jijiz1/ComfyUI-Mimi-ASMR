"""Validate a Mimi draft without changing it. Python 3.9+, standard library only."""
import argparse
import re
import sys
from pathlib import Path

TAG = re.compile(r"\[([^\[\]\n]*)\]|［([^［］\n]*)］")
DIRECTIONS = {"優しく", "囁き", "ゆっくりと", "耳元で", "照れながら", "からかうように",
              "笑いながら", "少し間を置いて", "甘えた声で", "明るく", "眠そうに"}
KNOWN = set((Path(__file__).resolve().parents[1] / "references" /
             "drama_tags.txt").read_text(encoding="utf-8-sig").splitlines())


def bounds(s):
    m = re.fullmatch(r"(\d+)(?:[-–](\d+))?", s)
    if not m:
        raise argparse.ArgumentTypeError("用 240 或 220-260 表示范围")
    lo, hi = int(m[1]), int(m[2] or m[1])
    if hi < lo:
        raise argparse.ArgumentTypeError("上限不能小于下限")
    return lo, hi


def read(name):
    if name == "-":
        return sys.stdin.buffer.read().decode("utf-8-sig")
    return Path(name).read_text(encoding="utf-8-sig")


def check(text, args):
    errors, notes, paras = [], [], []
    new = True
    for i, raw in enumerate(text.splitlines(), 1):
        s = raw.strip()
        if not s:
            new = True
            continue
        if new:
            paras.append([])
            new = False
        names = [m[1] if m[1] is not None else m[2] for m in TAG.finditer(s)]
        body = TAG.sub("", s)
        n = sum(c.isalnum() for c in body)
        paras[-1].append((i, n, len(names)))
        prefix = f"行 {i} "
        for label in names:
            if label not in KNOWN:
                errors.append(prefix + f"标签未收录 [{label}]")
        if re.search(r"[\[\]［］\\]|<[^>]+>|^\s*(?:~~~|`{3}|#{1,6}\s|[-*]\s|\d+[.)、]\s+)", body):
            errors.append(prefix + "含控制符、残缺标签或稿外标记")
        if not n and not names:
            errors.append(prefix + "没有可朗读的内容")
        if args.tags == "off" and (names or re.search(r"[（(].+?[）)]", body)):
            errors.append(prefix + "无指令模式含标签或括号注释")
        if "［" in s:
            errors.append(prefix + "表演指令请用半角方括号")
        for token in TAG.finditer(s):
            label = token[1] if token[1] is not None else token[2]
            if label in DIRECTIONS and not any(c.isalnum() for c in TAG.sub("", s[token.end():])):
                notes.append(prefix + f"[{label}] 后没有可读正文，请检查作用位置")
        if n < 4:
            notes.append(prefix + ("极短音可能静音或并入上一行" if n else "独立事件也占一段"))
        if n > 24:
            notes.append(prefix + "稳定优先可能再次分段")
        if re.search(r"[。！？!?]+[」』”’]*\s*[^。！？!?」』”’\s]", body):
            notes.append(prefix + "按句号和换行可能拆成多段")
        if re.search(r"…{2,}|\.{3,}|、{2,}", body):
            notes.append(prefix + "检查连续停顿")
        if len(names) > 1:
            notes.append(prefix + "确认多标签是否必要")

    def compare(label, value, limits):
        if limits and not limits[0] <= value <= limits[1]:
            errors.append(f"{label}为 {value}，目标 {limits[0]}–{limits[1]}")

    sizes = [sum(r[1] for r in p) for p in paras]
    counts = [sum(r[2] for r in p) for p in paras]
    num = sum(len(p) for p in paras)
    total, tags = sum(sizes), sum(counts)
    print(f"正文 {total} 字，剧情 {len(paras)} 段，非空 {num} 行，指令 {tags} 个")
    if not paras:
        errors.append("空稿")
    compare("总字数", total, args.chars)
    compare("剧情段数", len(paras), args.paragraphs)
    compare("非空行数", num, args.lines)
    compare("标签数", tags, args.tag_count)
    if args.tags in ("on", "sparse") and not tags:
        errors.append("缺少表演指令")
    if args.tags == "sparse" and tags > (num + 3) // 4:
        notes.append("指令较密，检查是否符合用户要求")
    for j, p in enumerate(paras, 1):
        print(f"段 {j}  共 {sizes[j-1]} 字，{counts[j-1]} 个指令，各行字数 " +
              " / ".join(str(r[1]) for r in p))
        compare(f"段 {j} 字数", sizes[j-1], args.per_paragraph)
        compare(f"段 {j} 标签数", counts[j-1], args.tags_per_paragraph)
        for i, n, _ in p:
            compare(f"行 {i} 字数", n, args.per_line)
    if args.compare:
        def plain(s):
            return TAG.sub("", s.replace("\r\n", "\n")).strip("\r\n")
        if plain(text) != plain(read(args.compare)):
            errors.append("去标签后的正文、标点或分行与对照稿不同")
    for msg in notes:
        print("提示  " + msg)
    for msg in errors:
        print("修订  " + msg)
    return bool(errors)


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("draft", help="UTF-8 纯日文台词文件，用 - 从标准输入读取")
    for flag in ("chars", "paragraphs", "lines", "per-paragraph", "per-line",
                 "tag-count", "tags-per-paragraph"):
        p.add_argument("--" + flag, type=bounds, metavar="N|MIN-MAX")
    p.add_argument("--tags", choices=("off", "on", "sparse", "free"), default="free")
    p.add_argument("--compare", help="无标签对照稿文件，严格比较去标签后的文字和换行")
    args = p.parse_args()
    try:
        return int(check(read(args.draft), args))
    except (OSError, UnicodeError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    sys.exit(main())
