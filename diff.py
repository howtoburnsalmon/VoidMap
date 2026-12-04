"""空白地図: 前の版と今の版を比べて、変化を out/changes.json に書く。

- 埋まった空白: 前の版で有意な空白だった組のうち、今の版で1件以上観測されたもの
- 新しい空白: 前の版で判定できていて（予想どおり・混雑・過疎）、今の版で有意な空白になったもの
- 混み始めた組: 今の版で有意に混雑していて、前の版より観測が大きく増えたもの
前の版は prev/ に置く（ワークフローが直前のReleaseから取ってくる）。前の版がなければ変化なしとして書く。
"""
import json, pathlib

OUT, PREV = pathlib.Path("out"), pathlib.Path("prev")


def load(d):
    p, s = d / "pairs.json", d / "stats.json"
    if not p.exists() or not s.exists():
        return None, None
    return {(r["a"], r["b"]) if r["a"] < r["b"] else (r["b"], r["a"]): r for r in json.load(open(p))["rows"]}, json.load(open(s))


def main():
    now, s_now = load(OUT)
    prev, s_prev = load(PREV)
    result = {"sweep": s_now["sweep"], "prev_sweep": s_prev["sweep"] if s_prev else None,
              "filled": [], "new_voids": [], "rising": []}
    if prev:
        both = [(k, prev[k], now[k]) for k in now.keys() & prev.keys()]
        pick = lambda r, p: {"a": r["a"], "b": r["b"], "observed": r["observed"], "expected": r["expected"],
                             "prev_observed": p["observed"], "prev_expected": p["expected"]}
        filled = [pick(n, p) for _, p, n in both if p["status"] == "void" and n["observed"] > 0]
        new = [pick(n, p) for _, p, n in both if n["status"] == "void" and p["status"] in ("normal", "crowded", "sparse")]
        rising = [pick(n, p) for _, p, n in both
                  if n["status"] == "crowded" and n["observed"] - p["observed"] >= 5]
        result["filled"] = sorted(filled, key=lambda r: (-r["observed"], -r["prev_expected"]))[:20]
        result["new_voids"] = sorted(new, key=lambda r: -r["expected"])[:20]
        result["rising"] = sorted(rising, key=lambda r: (-(r["observed"] + 1) / (r["prev_observed"] + 1), -r["observed"]))[:20]
    json.dump(result, open(OUT / "changes.json", "w"), ensure_ascii=False, indent=1)
    print(f"changes vs {result['prev_sweep']}: filled {len(result['filled'])}, new voids {len(result['new_voids'])}, rising {len(result['rising'])}")


if __name__ == "__main__":
    main()
