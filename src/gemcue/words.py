import re

CJK = "\u3005\u3040-\u30ff\u3400-\u9fff"
WHOLE = re.compile("金鑰|私鑰|小卡|生圖|存圖|原檔|桌面版|資料夾|初始化|資安|接法|這個|這類|這一件|整個|多個|第一個|有沒有|都能用|接著用|等下次|後一句|這張卡|貼進去|一下|全機|回傳|寫回|切回|"
                   "ログイン|ロック中|いつもの|そのまま|その他|秘密鍵|切り替え|書き戻す|確認し直せます|不自然|最適化|一度だけ|それ以外|数秒だけ|使い方|直し方")
HEAD = set("這那每各第一幾兩三不只再並就會要請把和或與用被由從為約已沒原換審看找選")
TAIL = set("的了時後前裡中內上下者們嗎吧過著到成進跑")
KANA = {"その", "この", "どれ", "いつ", "ここ", "ほか", "あと", "とき", "すぐ"}


def pieces(text, locale="zh_TW"):
    from CoreFoundation import (CFLocaleCreate, CFRangeMake, CFStringTokenizerAdvanceToNextToken, CFStringTokenizerCreate,
                                CFStringTokenizerGetCurrentTokenRange, kCFStringTokenizerUnitWordBoundary)
    if not re.search(f"[{CJK}]", text):
        return [text]
    tok = CFStringTokenizerCreate(None, text, CFRangeMake(0, len(text)), kCFStringTokenizerUnitWordBoundary, CFLocaleCreate(None, locale))
    inside = {i for m in WHOLE.finditer(text) for i in range(m.start() + 1, m.end())}
    ja, out, prev = locale.startswith("ja"), [], ""
    cuts = {m.start() for m in WHOLE.finditer(text)}
    while CFStringTokenizerAdvanceToNextToken(tok):
        cuts.add(CFStringTokenizerGetCurrentTokenRange(tok).location)
    cuts = sorted(cuts - inside | {0, len(text)})
    for word in (text[a:b] for a, b in zip(cuts, cuts[1:])):
        fits = (re.match(f"[{CJK}「（]", word) and re.search(f"[{CJK}A-Za-z0-9，。；：、！？）」]$", prev)
                or re.match("[A-Za-z0-9]", word) and re.search(f"[{CJK}，。；：、！？）」]$", prev))
        glued = prev in HEAD and not ja or (len(word) <= 2 and re.fullmatch("[\u3040-\u309f]+", word) and word not in KANA if ja else word in TAIL)
        if out and (not fits or glued and not re.search("[，。；：、！？）」]$", prev)):
            out[-1] += word
        else:
            out.append(word)
        prev = word
    return out


def wrap(text, width, measure, locale="zh_TW"):
    lines, line = [], ""
    for piece in (p for part in pieces(text, locale) for p in re.split("(?<= )", part)):
        for bit in [piece] if measure(piece.rstrip()) <= width else piece:
            if line and measure((line + bit).rstrip()) > width:
                lines.append(line.rstrip())
                line = ""
            line += bit
    return "\n".join([*lines, line])
