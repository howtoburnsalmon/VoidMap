# 空白地図の集計スクリプト: 一周ぶんの収集データ data/current/ から上位topicの全ペアの観測数・予想数・有意性を出す
import json, collections, itertools, math, datetime, glob, gzip, os, pathlib
import numpy as np
from scipy.stats import poisson
from scipy.cluster.hierarchy import linkage, leaves_list
from scipy.spatial.distance import pdist

TOP = int(os.environ.get("TOP", "300"))
from rules import MERGE, LANG, META, SPAM, SENSITIVE, clean
import kinds

state = json.load(open("data/current/state.json"))
SWEEP = state["sweep"]
repos = {}
for path in sorted(glob.glob("data/current/repos-*.jsonl.gz")):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for l in f:
            r = json.loads(l); repos[r["r"]] = r
N = len(repos)
sets = []
spam = 0
for r in repos.values():
    s = clean(r["t"])
    if s is None:
        spam += 1
        continue
    sets.append(s)
cnt = collections.Counter(t for s in sets for t in s)
topics = [t for t, _ in cnt.most_common(TOP)]
idx = {t: i for i, t in enumerate(topics)}
C = np.zeros((TOP, TOP), dtype=np.int64)
for s in sets:
    ids = sorted(idx[t] for t in s if t in idx)
    for a in ids:
        C[a, a] += 1
    for a, b in itertools.combinations(ids, 2):
        C[a, b] += 1; C[b, a] += 1
n = np.diag(C).copy()

# 並び順: PMI (正の部分) のベクトルの近さで階層クラスタリング
# 予想件数: topicを多く付けたリポジトリほど組を多く生むので、リポジトリごとのtopic数 k を織り込む。
# topic a がリポジトリ r に付く確率を p_a(r) = min(1, k_r * n_a / T)（T は全リポジトリのtopic数の合計）とし、
# E_ab = Σ_r p_a(r) p_b(r) とする。topicを盛ったリポジトリの組は「起きて当然」として扱われ、空白や混雑を水増ししない。
K = np.array([len([t for t in s if t in idx]) for s in sets], dtype=np.float64)
T = K.sum()
kv, kc = np.unique(K, return_counts=True)
E = np.zeros((TOP, TOP))
for k, c in zip(kv, kc):
    if k < 2: continue
    p = np.minimum(1.0, k * n / T)
    E += c * np.outer(p, p)
np.fill_diagonal(E, n)
# topicは「同じ世界」の中で固まって付くので、無関係を仮定した予想件数は、ふつうの組でも実際の数倍になる。
# そこで、予想件数を「ふつうの組」（予想5件以上の組の、観測÷予想の中央値）の水準に合わせて縮める。
iu = np.triu_indices(TOP, 1)
mask = E[iu] >= 5
CAL = float(2 ** np.median(np.log2((C[iu][mask] + 0.5) / (E[iu][mask] + 0.5)))) if mask.any() else 1.0
E = E * CAL
np.fill_diagonal(E, n)
P = np.log((C + 0.5) / (E + 0.5)); np.fill_diagonal(P, 0); P = np.clip(P, 0, None)
order = leaves_list(linkage(pdist(P + 1e-9, "cosine"), "average"))
rank = {int(t): k for k, t in enumerate(order)}

topic_rows = [{"topic": t, "repos": int(n[i]), "order": rank[i]} for i, t in enumerate(topics)]
pair_rows = []
for i, j in itertools.combinations(range(TOP), 2):
    o, e = int(C[i, j]), float(E[i, j])
    lo = poisson.cdf(o, e)          # 観測がここまで少ない確率
    hi = poisson.sf(o - 1, e)       # 観測がここまで多い確率
    r = math.log2((o + 0.5) / (e + 0.5))
    if o == 0 and lo < 0.05: st = "void"            # 何件かあるはずなのに0件
    elif r <= -2 and lo < 0.05: st = "sparse"       # ふつうの組の4分の1以下
    elif r >= 2 and hi < 0.05: st = "crowded"       # ふつうの組の4倍以上
    elif o == 0: st = "unknown"                     # 0件だが、予想も小さくて何とも言えない
    else: st = "normal"
    pair_rows.append({"a": topics[i], "b": topics[j], "observed": o, "expected": round(e, 2),
                      "ratio": round(math.log2((o + 0.5) / (e + 0.5)), 3), "status": st})

# 混雑した組を「自明・同じ世界・中間・世界をまたぐ」に分ける（kinds.py）。言い換えの候補は人が見直すために出す。
aliases = kinds.annotate(pair_rows, topics, n, C, E)

src = open(__file__).read()
meta = [{"label": "build.py", "value": src, "type": "code", "lang": "python"},
        {"label": "License", "value": "CC BY-SA 4.0 — 空白地図（VoidMap）by howtoburnsalmon"},
        {"label": "Input", "value": f"sweep {SWEEP}: {N} public repositories (stars>=10, topics>=1) created {state['start']}..{state['end']}, all collected via GitHub search API"}]
summary = collections.Counter(p["status"] for p in pair_rows)
kinds_count = collections.Counter(p["kind"] for p in pair_rows if "kind" in p)
stats = {"sweep": SWEEP, "start": state["start"], "end": state["end"], "repos": N - spam, "spam_excluded": spam,
         "calibration": round(CAL, 4), "topics": TOP,
         "pairs": len(pair_rows), **{k: summary.get(k, 0) for k in ("void", "sparse", "crowded", "normal", "unknown")},
         **{f"crowded_{k}": kinds_count.get(k, 0) for k in ("trivial", "within", "mid", "bridge")}}

out = pathlib.Path("out")
out.mkdir(exist_ok=True)
json.dump({"rows": topic_rows, "meta": meta}, open(out / "topics.json", "w"), ensure_ascii=False)
json.dump({"rows": pair_rows, "meta": meta}, open(out / "pairs.json", "w"), ensure_ascii=False, separators=(",", ":"))
json.dump({"aliases": aliases,
           "trivial": [{"a": p["a"], "b": p["b"], "why": p["why"], "observed": p["observed"]}
                       for p in sorted(pair_rows, key=lambda p: -p["observed"]) if p.get("kind") == "trivial"]},
          open(out / "review.json", "w"), ensure_ascii=False, indent=1)
with gzip.open(out / f"void-map-{SWEEP}.json.gz", "wt", encoding="utf-8") as f:
    json.dump({"stats": stats, "topics": topic_rows, "pairs": pair_rows}, f, ensure_ascii=False, separators=(",", ":"))
json.dump(stats, open(out / "stats.json", "w"), ensure_ascii=False, indent=1)
(pathlib.Path("notes.md")).write_text(
    f"{stats['start']}〜{stats['end']}に作られた、スター10以上・topicありの公開リポジトリ {N:,} 件から作った版。"
    f"有意な空白 {stats['void']:,} 組、有意な混雑 {stats['crowded']:,} 組。\n\n"
    "0件は「この版のデータで、2つのtopicが同じリポジトリに付いていなかった」という意味でしかない。読み方と限界は README を参照。\n\n"
    "データのライセンス: CC BY-SA 4.0（空白地図（VoidMap）by howtoburnsalmon）。詳しくは LICENSE-DATA.md。\n",
    encoding="utf-8")
index_path = pathlib.Path("data") / "snapshots.json"
index = json.load(open(index_path)) if index_path.exists() else []
index = [x for x in index if x["sweep"] != SWEEP] + [stats]
index.sort(key=lambda x: x["sweep"])
json.dump(index, open(index_path, "w"), ensure_ascii=False, indent=1)
print(json.dumps(stats, ensure_ascii=False))
