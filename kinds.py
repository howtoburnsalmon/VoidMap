"""空白地図: 混雑している組を、性質で3つに分ける。

- 自明（trivial）: 片方がもう片方の版違い・一部分・言い換えで、一緒にあって当然の組。
    version  windows-10 × windows-11 のように、末尾の数字だけが違う
    parent   discord × discord-bot のように、片方の名前がもう片方に含まれる
    child    hacs × home-assistant のように、小さい方のtopicが付いていれば、ほぼ必ず大きい方も付いている
    curated  rules.TRIVIAL に人が登録した組
- 同じ世界（within）: 2つのtopicの「付き合いの顔ぶれ」がよく似ている。同じ界隈の中の、当然に近い混雑。
- 世界をまたぐ（bridge）: 顔ぶれが似ていないのに、よく一緒に現れる。界隈と界隈をつなぐ組み合わせ。
  同じ綴りで別の意味のtopic（Spring フレームワークと、ばねのアニメーション、など）もここに出やすい。

「付き合いの顔ぶれ」は、各topicが他のどのtopicと予想より多く一緒に現れるか（正のPMI）を並べたベクトルで、
2つのtopicの近さは、お互いの列を除いた2本のベクトルのコサイン類似度（0〜1）。
"""
import re
import numpy as np
from rules import TRIVIAL, NOT_TRIVIAL

CHILD_SHARE = 0.8      # 小さい方のtopicのうち、これ以上の割合に大きい方も付いていれば「子」
CHILD_SIZE = 0.5       # 小さい方が大きい方のこの割合以下の大きさであること
WITHIN = 0.6           # 顔ぶれの近さがこれ以上なら「同じ世界」
BRIDGE = 0.35          # これ未満なら「世界をまたぐ」。間は「中間」
ALIAS_SHARE = 0.4      # 両方向とも、これ以上の割合で一緒に付いていれば「言い換えかもしれない」


def _toks(t):
    return [x for x in re.split(r"[-_.]", t) if x]


def _stem(t):
    return re.sub(r"[-_.]?v?\d+$", "", t)


def name_kind(a, b):
    if a != b and _stem(a) == _stem(b) and _stem(a):
        return "version"
    ta, tb = _toks(a), _toks(b)
    short, long_ = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
    if short != long_ and (long_[:len(short)] == short or long_[-len(short):] == short):
        return "parent"
    return None


def context_similarity(C, E):
    """上位topic同士の「付き合いの顔ぶれ」の行列から、組ごとの近さを返す関数を作る。"""
    M = np.clip(np.log2((C + 0.5) / (E + 0.5)), 0, None).astype(np.float64)
    np.fill_diagonal(M, 0)
    sq = (M ** 2).sum(axis=1)

    def sim(i, j):
        # 対角は0なので、お互いの列を除いた内積は M[i]·M[j] のまま。長さからだけ、相手の列を引く。
        dot = float(M[i] @ M[j])
        den = np.sqrt((sq[i] - M[i, j] ** 2) * (sq[j] - M[j, i] ** 2))
        return float(dot / den) if den > 0 else 0.0
    return sim


def annotate(pair_rows, topics, n, C, E):
    """混雑した組に kind（trivial / within / mid / bridge）と、近さ ctx を書き足す。
    名寄せの候補（言い換えかもしれない組）を返す。"""
    idx = {t: i for i, t in enumerate(topics)}
    sim = context_similarity(C, E)
    trivial = {frozenset(p) for p in TRIVIAL}
    not_trivial = {frozenset(p) for p in NOT_TRIVIAL}
    aliases = []
    for r in pair_rows:
        if r["status"] != "crowded":
            continue
        a, b, o = r["a"], r["b"], r["observed"]
        i, j = idx[a], idx[b]
        na, nb = int(n[i]), int(n[j])
        small, big = (na, nb) if na <= nb else (nb, na)
        share_small = o / small if small else 0.0     # 小さい方のうち、大きい方も付いている割合
        share_big = o / big if big else 0.0
        key = frozenset((a, b))
        why = None
        if key in trivial:
            why = "curated"
        elif key not in not_trivial:
            why = name_kind(a, b)
            if why is None and share_small >= CHILD_SHARE and small <= CHILD_SIZE * big:
                why = "child"
        r["ctx"] = round(sim(i, j), 3)
        if why:
            r["kind"], r["why"] = "trivial", why
        elif r["ctx"] >= WITHIN:
            r["kind"] = "within"
        elif r["ctx"] < BRIDGE:
            r["kind"] = "bridge"
        else:
            r["kind"] = "mid"
        if share_small >= ALIAS_SHARE and share_big >= ALIAS_SHARE and key not in not_trivial:
            aliases.append({"a": a, "b": b, "observed": o, "share_a": round(o / na, 3), "share_b": round(o / nb, 3)})
    aliases.sort(key=lambda x: -min(x["share_a"], x["share_b"]))
    return aliases
