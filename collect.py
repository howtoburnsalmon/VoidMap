"""空白地図: GitHub公開リポジトリのtopicを巡回収集する。

一周（sweep）= 2008-01-01 から、その周を始めた日の前日までに作られた「スター10以上・topicあり」の全リポジトリ。
- 作成日×スター数の区間ごとに検索APIで取得する。1区間が1000件を超えたら、スター数の範囲を二分し、
  それ以上分けられなければ作成時刻の範囲を二分して取り直す。
- 環境変数 LAYER=low でスター1〜9の層も同じ方法で集められる（いまは使っていない。日陰は probe.py が空白ごとに調べる）。
- 途中経過は data/current/ に置き、Actions のキャッシュで実行をまたいで引き継ぐ（生データはgitに入れない）。
- 一周取り終えると data/current/COMPLETE を置く。集計（build.py）と版の公開の後、`python collect.py reset` で次の周を始める。
- 保存するのはリポジトリ名・スター数・topic・作成日・説明文（先頭500字）だけ。ユーザーの個人情報は取らない。
- レート制限を守る: 認証時は検索30回/分。制限に当たったら、GitHubが示す時刻まで待つ。
"""
import datetime, gzip, json, os, pathlib, shutil, sys, time, urllib.error, urllib.parse, urllib.request

TOKEN = os.environ.get("GITHUB_TOKEN", "")
BUDGET = float(os.environ.get("BUDGET_SECONDS", "18000"))
START = os.environ.get("SNAPSHOT_START", "2008-01-01")
LAYER = os.environ.get("LAYER", "top")
MIN_STARS, MAX_STARS = {"top": (10, None), "low": (1, 9)}[LAYER]
DESC_LEN = 500 if LAYER == "top" else 200
PAUSE = 2.05 if TOKEN else 6.1  # 1回あたりの最短間隔。30回/分 か 10回/分 に収める

DATA = pathlib.Path("data")
SUFFIX = "" if LAYER == "top" else f"-{LAYER}"
CUR = DATA / f"current{SUFFIX}"
STATE = CUR / "state.json"
COMPLETE = CUR / "COMPLETE"
PROGRESS = DATA / f"progress{SUFFIX}.json"
SNAPSHOTS = DATA / f"snapshots{SUFFIX}.json"
T0 = time.time()


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def published():
    p = SNAPSHOTS
    return {x["sweep"] for x in json.loads(p.read_text())} if p.exists() else set()


def unique_id(base):
    """公開済みの版と重ならない周のIDを返す（同じ日に2周目が始まったら 2026-12-01-2 のようにする）。"""
    taken, sid, k = published(), base, 2
    while sid in taken:
        sid, k = f"{base}-{k}", k + 1
    return sid


def new_state():
    today = datetime.datetime.now(datetime.timezone.utc).date()
    return {"sweep": unique_id(today.isoformat()), "start": START, "end": (today - datetime.timedelta(days=1)).isoformat(),
            "day": START, "queue": None, "requests": 0, "repos": 0, "started_at": now()}


def save(state):
    CUR.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state))
    public = {k: v for k, v in state.items() if k != "queue"}
    public["layer"] = LAYER
    public["complete"] = COMPLETE.exists()
    public["updated_at"] = now()
    PROGRESS.write_text(json.dumps(public, ensure_ascii=False, indent=1) + "\n")


def migrate():
    """初版のレイアウト（data/state.json と data/repos-*.jsonl.gz をgitに置く形）から引き継ぐ。"""
    old = DATA / "state.json"
    if not old.exists() or STATE.exists():
        return
    CUR.mkdir(parents=True, exist_ok=True)
    for p in DATA.glob("repos-*.jsonl.gz"):
        shutil.move(str(p), CUR / p.name)
    o = json.loads(old.read_text())
    s = new_state()
    s.update({"sweep": "2026-12-01", "end": os.environ.get("FIRST_SWEEP_END", "2026-11-30"),
              "day": o["day"], "queue": o.get("queue"), "requests": o.get("requests", 0)})
    old.unlink()
    (DATA / "DONE").unlink(missing_ok=True)
    if datetime.date.fromisoformat(s["day"]) > datetime.date.fromisoformat(s["end"]):
        COMPLETE.write_text(now() + "\n")
    save(s)
    print(f"migrated first sweep, next day {s['day']}", flush=True)


def reset():
    shutil.rmtree(CUR, ignore_errors=True)
    s = new_state()
    save(s)
    print(f"new sweep {s['sweep']}: {s['start']}..{s['end']}", flush=True)


def stars_q(lo, hi):
    return f"stars:>={lo}" if hi is None else f"stars:{lo}..{hi}"


def search(q, page):
    url = "https://api.github.com/search/repositories?" + urllib.parse.urlencode(
        {"q": q, "per_page": 100, "page": page})
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28",
               "User-Agent": "void-map-collector"}
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    for attempt in range(8):
        t = time.time()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as r:
                body = json.load(r)
            time.sleep(max(0.0, PAUSE - (time.time() - t)))  # 通信にかかった時間を差し引いて待つ
            return body
        except urllib.error.HTTPError as e:
            if e.code in (403, 429):
                wait = int(e.headers.get("Retry-After") or 0)
                reset_at = int(e.headers.get("X-RateLimit-Reset") or 0)
                wait = max(wait, reset_at - int(time.time()) + 2, 30)
                print(f"rate limited, waiting {wait}s", flush=True)
                time.sleep(min(wait, 900))
            elif e.code == 422:
                return {"total_count": 0, "items": []}
            else:
                time.sleep(10 * (attempt + 1))
        except Exception:
            time.sleep(10 * (attempt + 1))
    raise RuntimeError(f"giving up on {q} page {page}")


def window(day, t0, t1):
    """その日の t0〜t1 秒（UTC）を、検索の created: の範囲にする。t0 が None なら1日まるごと。"""
    if t0 is None:
        return day.isoformat()
    f = lambda t: f"{day.isoformat()}T{t // 3600:02d}:{t % 3600 // 60:02d}:{t % 60:02d}Z"
    return f"{f(t0)}..{f(t1)}"


def collect():
    if LAYER == "top":
        migrate()
    state = json.loads(STATE.read_text()) if STATE.exists() else new_state()
    if state["sweep"] in published() and not COMPLETE.exists():
        state["sweep"] = unique_id(state["sweep"][:10])
        print(f"renamed sweep to {state['sweep']} to keep the published version intact", flush=True)
        save(state)
    if COMPLETE.exists():
        print("sweep complete; waiting for build"); save(state); return
    end = datetime.date.fromisoformat(state["end"])
    written, last_month = 0, None
    while time.time() - T0 < BUDGET:
        day = datetime.date.fromisoformat(state["day"])
        if day.strftime("%Y-%m") != last_month:
            last_month = day.strftime("%Y-%m")
            print(f"[{(time.time() - T0) / 60:6.1f} min] {LAYER} sweep {state['sweep']} at {last_month} | repos this run {written} | requests total {state['requests']}", flush=True)
        if day > end:
            COMPLETE.write_text(now() + "\n")
            save(state); print("sweep complete", flush=True); return
        if state["queue"] is None:
            state["queue"] = [[MIN_STARS, MAX_STARS, None, None]]
        if not state["queue"]:
            state["day"] = (day + datetime.timedelta(days=1)).isoformat()
            state["queue"] = None
            save(state)
            continue
        lo, hi, t0, t1 = (state["queue"][-1] + [None, None])[:4]
        q = f"created:{window(day, t0, t1)} {stars_q(lo, hi)} topics:>=1"
        first = search(q, 1); state["requests"] += 1
        total = first["total_count"]
        if total > 1000 and (hi is None or hi > lo):          # まずスター数で分ける
            mid = lo * 4 if hi is None else (lo + hi) // 2
            state["queue"].pop()
            state["queue"] += [[lo, mid, t0, t1], [mid + 1, hi, t0, t1]]
            save(state)
            continue
        if total > 1000 and (t0 is None or t1 > t0):           # 次に作成時刻で分ける
            a, b = (0, 86399) if t0 is None else (t0, t1)
            m = (a + b) // 2
            state["queue"].pop()
            state["queue"] += [[lo, hi, a, m], [lo, hi, m + 1, b]]
            save(state)
            continue
        if total > 1000:
            print(f"truncated: {q} has {total} results, kept 1000", flush=True)
            state["truncated"] = state.get("truncated", 0) + total - 1000
        items = list(first["items"])
        for page in range(2, min(10, (total + 99) // 100) + 1):
            items += search(q, page)["items"]; state["requests"] += 1
        with gzip.open(CUR / f"repos-{day.year}.jsonl.gz", "at", encoding="utf-8") as out:
            for it in items:
                out.write(json.dumps({"r": it["full_name"], "s": it["stargazers_count"],
                                      "t": it["topics"], "d": day.isoformat(),
                                      "x": (it.get("description") or "")[:DESC_LEN]}, ensure_ascii=False) + "\n")
        written += len(items); state["repos"] += len(items)
        state["queue"].pop()
        save(state)
    save(state)
    print(f"budget used; sweep {state['sweep']} next day {state['day']}, repos this run {written}, requests total {state['requests']}")


if __name__ == "__main__":
    reset() if sys.argv[1:] == ["reset"] else collect()
