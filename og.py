"""空白地図: 版ごとの共有用画像（1200×630）を作る。out/ の集計結果から out/og.png を出力する。

左に地図の縮小図、右に題名と、その版でいちばん「あってもおかしくない」空白を1組載せる。
日本語の表示には Noto CJK フォント（Ubuntu の fonts-noto-cjk）を使う。
"""
import json, pathlib
from PIL import Image, ImageDraw, ImageFont

OUT = pathlib.Path("out")
FONT_DIR = pathlib.Path("/usr/share/fonts/opentype/noto")
PAPER, INK, MUTED, FAINT = (247, 244, 236), (35, 33, 29), (109, 104, 94), (230, 224, 210)
VOID, CROWD, NORMAL = (200, 68, 42), (43, 74, 126), (217, 210, 193)


def font(name, size):
    path = FONT_DIR / name
    for i in range(8):  # .ttc の中から日本語版（JP）の書体を探す
        try:
            f = ImageFont.truetype(str(path), size, index=i)
        except OSError:
            break
        if "JP" in " ".join(f.getname()):
            return f
    return ImageFont.truetype(str(path), size)


def main():
    topics = json.load(open(OUT / "topics.json"))["rows"]
    pairs = json.load(open(OUT / "pairs.json"))["rows"]
    stats = json.load(open(OUT / "stats.json"))
    n = len(topics)
    pos = {r["topic"]: r["order"] for r in topics}

    # 地図の縮小図: 1マス=1ピクセルで描いてから拡大する
    m = Image.new("RGB", (n, n), PAPER)
    px = m.load()
    for r in pairs:
        i, j = pos[r["a"]], pos[r["b"]]
        s = r["status"]
        if s == "void": c = VOID
        elif s == "sparse": c = tuple(int(a * .45 + b * .55) for a, b in zip(VOID, PAPER))
        elif s == "normal": c = NORMAL
        elif s == "crowded":
            k = min(1.0, 0.3 + r["ratio"] / 7)
            c = tuple(int(a * k + b * (1 - k)) for a, b in zip(CROWD, PAPER))
        else: continue
        px[j, i] = c; px[i, j] = c
    side = 546
    m = m.resize((side, side), Image.NEAREST)

    img = Image.new("RGB", (1200, 630), PAPER)
    img.paste(m, (42, 42))
    d = ImageDraw.Draw(img)
    d.rectangle([41, 41, 42 + side, 42 + side], outline=FAINT)

    x = 640
    serif = "NotoSerifCJK-Regular.ttc"; sans = "NotoSansCJK-Regular.ttc"
    d.text((x, 60), "空白地図", font=font(serif, 76), fill=INK)
    d.text((x, 160), "GitHubのtopic同士が、まだ出会っていない場所", font=font(sans, 22), fill=MUTED)

    voids = sorted((r for r in pairs if r["status"] == "void"), key=lambda r: -r["expected"])
    if voids:
        v = voids[0]
        d.line([(x, 250), (x, 400)], fill=VOID, width=4)
        size = 46
        while size > 26 and d.textlength(f"{v['a']} × {v['b']}", font=font(serif, size)) > 1200 - x - 70:
            size -= 2
        d.text((x + 24, 262), f"{v['a']} × {v['b']}", font=font(serif, size), fill=INK)
        d.text((x + 24, 330), f"予想 {v['expected']:.0f}件 ／ 観測 0件", font=font(sans, 28), fill=VOID)
    d.text((x, 470), f"有意な空白 {stats['void']:,} 組 ・ 有意な混雑 {stats['crowded']:,} 組", font=font(sans, 22), fill=INK)
    d.text((x, 506), f"スター10以上の公開リポジトリ {stats['repos']:,} 件から", font=font(sans, 20), fill=MUTED)
    d.text((x, 538), f"版 {stats['sweep']}", font=font(sans, 20), fill=MUTED)
    img.save(OUT / "og.png", optimize=True)
    print("og.png written")


if __name__ == "__main__":
    main()
