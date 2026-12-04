"""空白地図: 版ができたあと、空白の組だけを1組ずつ検索して「日陰」を調べる。

地図の本体はスター10以上だけを集めて作る。その下の層（スター0〜9）を丸ごと集めるのは重すぎるので、
空白の組についてだけ、GitHubの検索に直接問い合わせる。

組ごとの問い合わせ:
  1. topic:a topic:b            … スターの数を問わず、両方のtopicを持つリポジトリの件数と、先頭100件の実例
                                   （100件以下なら、実例からスター0とスター1〜9の内訳もわかる）
  2. "a" "b" in:name,description … topicの有無を問わず、名前か説明文に両方の言葉があるリポジトリの件数
                                   （1 が0件だった「どの層にもない空白」だけ）
名寄せでまとめたtopic（go と golang など）は、元の名前の組み合わせごとに問い合わせて足し合わせる。

入力: out/pairs.json（その版の組）。途中経過は data/probe/ に置き、Actions のキャッシュで引き継ぐ。
全部終わったら out/pairs.json の各組に "probe" を書き足し、out/stats.json に内訳を足し、out/probe.json を出す。
"""
import itertools, json, os, pathlib, time, urllib.error, urllib.parse, urllib.request
from rules import MERGE, SPAM

TOKEN = os.environ.get("GITHUB_TOKEN", "")
BUDGET = float(os.environ.get("BUDGET_SECONDS", "18000"))
PAUSE = 2.05 if TOKEN else 6.1
OUT = pathlib.Path("out")
WORK = pathlib.Path("data/probe")
RESULTS = WORK / "results.jsonl"
T0 = time.time()

ALIASES = {}
for raw, merged in MERGE.items():
    ALIASES.setdefault(merged, [merged]).append(raw)


def search(q):
    url = "https://api.github.com/search/repositories?" + urllib.parse.urlencode({"q": q, "per_page": 100})
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "void-map-probe"}
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    for attempt in range(8):
        t = time.time()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as r:
                body = json.load(r)
            time.sleep(max(0.0, PAUSE - (time.time() - t)))
            return body
        except urllib.error.HTTPError as e:
            if e.code in (403, 429):
                reset_at = int(e.headers.get("X-RateLimit-Reset") or 0)
                wait = max(int(e.headers.get("Retry-After") or 0), reset_at - int(time.time()) + 2, 30)
                print(f"rate limited, waiting {wait}s", flush=True)
                time.sleep(min(wait, 900))
            elif e.code == 422:
                return {"total_count": 0, "items": []}
            else:
                time.sleep(10 * (attempt + 1))
        except Exception:
            time.sleep(10 * (attempt + 1))
    raise RuntimeError(f"giving up on {q}")


def topic_query(a, b, extra=""):
    """名寄せ前の名前の組み合わせごとに検索して、件数を足し、実例を集める。"""
    total, items = 0, []
    for x, y in itertools.product(ALIASES.get(a, [a])[:3], ALIASES.get(b, [b])[:3]):
        d = search(f"topic:{x} topic:{y} {extra}".strip())
        total += d["total_count"]
        items += [i for i in d["items"] if not (SPAM & set(i.get("topics", [])))]
    uniq = {i["full_name"]: i for i in items}           # 名寄せの組み合わせ間で重なったものは1件に
    return total, list(uniq.values())


def probe(row):
    a, b = row["a"], row["b"]
    n_all, items = topic_query(a, b)
    complete = n_all <= len(items)          # 全件が実例に入っていれば、スター別の内訳が正確にわかる
    n_zero = sum(i["stargazers_count"] == 0 for i in items) if complete else None
    owners = len({i["full_name"].split("/")[0].lower() for i in items})
    ex = sorted(items, key=lambda i: -i["stargazers_count"])[:5]
    res = {"a": a, "b": b, "all": n_all, "zero": n_zero,
           "low": sum(0 < i["stargazers_count"] < 10 for i in items) if complete else None,
           "owners": owners,
           "ex": [{"r": i["full_name"], "s": i["stargazers_count"], "x": (i.get("description") or "")[:120]} for i in ex]}
    if n_all == 0:
        words = lambda t: " ".join(t.replace("-", " ").split())
        d = search(f'"{words(a)}" "{words(b)}" in:name,description')
        res["text"] = d["total_count"]
        res["text_ex"] = [{"r": i["full_name"], "s": i["stargazers_count"], "x": (i.get("description") or "")[:120]}
                          for i in sorted(d["items"], key=lambda i: -i["stargazers_count"])[:3]]
    return res


def main():
    pairs = json.load(open(OUT / "pairs.json"))
    targets = sorted((r for r in pairs["rows"] if r["status"] == "void"), key=lambda r: -r["expected"])  # 意味深な空白から順に
    version = json.load(open(OUT / "stats.json"))["sweep"]
    WORK.mkdir(parents=True, exist_ok=True)
    vfile = WORK / "version"
    if not vfile.exists() or vfile.read_text().strip() != version:   # 前の版の途中経過なら捨てる
        RESULTS.unlink(missing_ok=True)
        vfile.write_text(version + "\n")
    done = {}
    if RESULTS.exists():
        for line in RESULTS.read_text().splitlines():
            r = json.loads(line); done[(r["a"], r["b"])] = r
    todo = [r for r in targets if (r["a"], r["b"]) not in done]
    print(f"probe: {len(done)} done, {len(todo)} to go", flush=True)
    with open(RESULTS, "a") as f:
        for k, row in enumerate(todo):
            if time.time() - T0 > BUDGET:
                break
            res = probe(row)
            f.write(json.dumps(res, ensure_ascii=False) + "\n"); f.flush()
            done[(row["a"], row["b"])] = res
            if k % 200 == 0:
                print(f"[{(time.time() - T0) / 60:6.1f} min] probed {len(done)}/{len(targets)}", flush=True)
    progress = {"version": version, "done": len(done), "total": len(targets),
                "complete": len(done) >= len(targets)}
    pathlib.Path("data/probe-progress.json").write_text(json.dumps(progress, ensure_ascii=False, indent=1) + "\n")
    if not progress["complete"]:
        print(f"budget used; probed {len(done)}/{len(targets)}", flush=True)
        return

    # 結果を版に書き足す
    for r in pairs["rows"]:
        p = done.get((r["a"], r["b"]))
        if p:
            r["probe"] = {k: v for k, v in p.items() if k not in ("a", "b")}
    json.dump(pairs, open(OUT / "pairs.json", "w"), ensure_ascii=False, separators=(",", ":"))
    stats = json.load(open(OUT / "stats.json"))
    vrows = [r for r in pairs["rows"] if r["status"] == "void" and "probe" in r]
    stats.update({"probed": len(done),
                  "void_true": sum(r["probe"]["all"] == 0 for r in vrows),
                  "void_shade": sum(r["probe"]["all"] > 0 for r in vrows),
                  "void_true_text": sum(r["probe"]["all"] == 0 and r["probe"].get("text", 0) == 0 for r in vrows)})
    json.dump(stats, open(OUT / "stats.json", "w"), ensure_ascii=False, indent=1)
    json.dump(list(done.values()), open(OUT / "probe.json", "w"), ensure_ascii=False, separators=(",", ":"))
    print("probe complete:", json.dumps({k: stats[k] for k in ("probed", "void_true", "void_shade", "void_true_text")}), flush=True)


if __name__ == "__main__":
    main()
