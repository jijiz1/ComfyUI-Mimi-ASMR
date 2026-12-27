"""Offline, deterministic cleanup of Japanese synthesis text. No model or network calls."""
from functools import lru_cache
from pathlib import Path
import logging
import re

ROOT = Path(__file__).resolve().parent
MODES = ["关闭", "轻度优化", "稳定优先"]
TAG = r"\[[^\[\]\n]*\]|［[^［］\n]*］"
TOKENS = re.compile(TAG)
WHISPER = re.compile(r"<\s*(/?)\s*whisper\s*>", re.I)
ALIASES = {
    "whisper": "囁き", "耳语": "囁き", "耳語": "囁き", "囁く": "囁き",
    "ささやき": "囁き", "ささやく": "囁き", "囁き声で": "囁き",
    "小声で": "囁き", "声を潜めて": "囁き", "小さく笑う": "くすくす笑い",
    "少し照れた声で": "照れながら", "少し茶化すように": "からかうように",
    "息を吹きかけるように": "息を吐きながら",
    "気まずそうに小さく笑う": "くすくす笑い", "耳に唇を近づけて": "耳元で",
    "ほとんど息のように": "囁き",
}


@lru_cache(maxsize=1)
def supported_tags():
    return frozenset((ROOT / "drama_tags.txt").read_text(encoding="utf-8").splitlines())


def normalize_tag(token, stable):
    label = token[1:-1].strip()
    label = ALIASES.get(label.lower(), label)
    if not stable:
        return f"[{label}]" if label else ""
    for part in re.split(r"[、,，]", label):
        name = ALIASES.get(part.strip().lower(), part.strip())
        if name in supported_tags():
            return f"[{name}]"
    return ""


def length(text):
    return sum(c.isalnum() for c in TOKENS.sub("", text))


def normalize_row(row, stable):
    row = WHISPER.sub(lambda m: "" if m[1] else "[囁き]", row)
    # Protect punctuation inside stage directions while editing spoken text.
    def clean(s):
        s = re.sub(r"(?:[⋯…]+|\.{3,}|。{2,})", "…", s)
        s = re.sub(r"(?<!\d)[,，、]+|[,，、]+(?!\d)", "、", s)
        s = re.sub(r"([!?！？])\1+", r"\1", s)
        s = re.sub(r"、+(?=[。！？!?])", "", s)
        return re.sub(r"[\t \u3000]+", " ", s)

    out = []
    start = 0
    for match in TOKENS.finditer(row):
        out.append(clean(row[start:match.start()]))
        out.append(normalize_tag(match[0], stable))
        start = match.end()
    out.append(clean(row[start:]))
    row = "".join(out).strip()
    if stable:
        row = re.sub(r"(\])\s*", r"\1", row)
        row = re.sub(r"(^|\]|[。！？!?])[…、\s]+", r"\1", row)
    return row


def long_parts(text, limit):
    """Favor breaks at punctuation, then Japanese phrase boundaries, outside tags."""
    while length(text) > limit:
        plain = TOKENS.sub(lambda m: " " * len(m[0]), text)
        positions = [i for i, ch in enumerate(plain) if ch.isalnum()]
        start = positions[limit//2 - 1]
        end = positions[limit]
        cut = max(plain.rfind(c, start, end) for c in "、。！？!?；;") + 1
        if not cut:
            candidates = list(re.finditer(r"から|けど|ので|ても|のに|ながら|[はをがにでと]", plain[start:end]))
            cut = start + candidates[-1].end() if candidates else 0
        if not cut:
            # Never split a bracketed direction, or force a cut through a long identifier.
            if len(positions) <= limit * 2:
                break
            cut = positions[limit - 1] + 1
        yield text[:cut].strip()
        text = text[cut:].strip()
    if text:
        yield text


def prepare_part(part, mode, *, allow_split=True):
    if mode == MODES[0]:
        yield part
        return
    stable = mode == MODES[2]
    if not length(part) and not TOKENS.search(part):
        return
    phrases = long_parts(part, 24 if stable else 36) if allow_split else (part,)
    for phrase in phrases:
        if stable:
            phrase = phrase.replace("…", "、").strip("、 ")
            if length(phrase) <= 14:
                # Keep a natural beat after an interjection, and between numbers.
                lead = re.match(r"^(?:\[[^\]]*\])*(?:あっ?|えっ?|ねえ|ねぇ|うん|ふふっ?|ほら|あのね)、", phrase)
                pos = lead.end() if lead else 0
                phrase = phrase[:pos] + re.sub(r"(?<!\d)、|、(?!\d)", "", phrase[pos:])
            phrase = re.sub(r"、+(?=[。！？!?])", "", phrase)
        if phrase:
            yield phrase


# Open JTalk is optional. Only use an existing UTF-8 dictionary. The package's
# automatic dictionary installer is deliberately not called.
@lru_cache(maxsize=1)
def local_reader():
    from importlib.util import find_spec, module_from_spec
    from importlib.machinery import PathFinder, ExtensionFileLoader
    try:
        config = ROOT / "kana_dir.txt"
        if config.is_file():
            folder = Path(config.read_text(encoding="utf-8-sig").strip())
        else:
            package = find_spec("pyopenjtalk")
            if not package or not package.origin:
                return None
            folder = Path(package.origin).parent
        dic = folder / "open_jtalk_dic_utf_8-1.11"
        if not all((dic / f).is_file() for f in ("sys.dic", "matrix.bin", "unk.dic", "char.bin")):
            return None
        spec = PathFinder.find_spec("openjtalk", [str(folder)])
        if spec and isinstance(spec.loader, ExtensionFileLoader):
            module = module_from_spec(spec)
            spec.loader.exec_module(module)
            return module.OpenJTalk(dn_mecab=str(dic).encode("utf-8"))
    except (ImportError, OSError, ValueError, RuntimeError) as exc:
        logging.warning("[Mimi] 无法加载本地读音词典，保留原文。%s", exc)
    return None


KANJI = re.compile(r"[一-龯々]")
JAPANESE = re.compile(r"[一-龯々ぁ-ゖァ-ヺー]+")
KANA_MAP = str.maketrans({n: n-0x60 for n in range(0x30A1, 0x30F7)})


def to_kana(text, reader):
    def convert(match):
        phrase = match[0]
        if not KANJI.search(phrase):
            return phrase
        tokens = reader.run_frontend(phrase)
        if "".join(t["string"] for t in tokens) != phrase:
            return phrase
        return "".join(t["read"].translate(KANA_MAP)
                       if KANJI.search(t["string"]) and re.fullmatch("[ァ-ヺー]+", t["read"])
                       else t["string"] for t in tokens)

    return "".join(chunk if TOKENS.fullmatch(chunk) else JAPANESE.sub(convert, chunk)
                   for chunk in re.split(f"({TAG})", text))
