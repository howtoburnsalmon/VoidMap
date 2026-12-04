"""空白地図: topicの名寄せ・除外のルール。上の層（build.py）と下の層（build_low.py）で共通に使う。"""

# 同義語の名寄せ (左 → 右に統合)
MERGE = {"golang":"go","reactjs":"react","vuejs":"vue","vue3":"vue","node":"nodejs","python3":"python",
 "c-plus-plus":"cpp","c-sharp":"csharp","artificial-intelligence":"ai","natural-language-processing":"nlp",
 "large-language-models":"llm","ai-agent":"ai-agents","agent":"ai-agents","agents":"ai-agents",
 "model-context-protocol":"mcp","unity3d":"unity","homeassistant":"home-assistant","k8s":"kubernetes",
 "nvim":"neovim","postgres":"postgresql","gamedev":"game-development","neural-networks":"neural-network",
 "convolutional-neural-networks":"cnn","springboot":"spring-boot","expressjs":"express","rust-lang":"rust",
 "transformers":"transformer","algorithm":"algorithms","css3":"css","html5":"html","cryptocurrency":"crypto",
 "plugins":"plugin","text-to-speech":"tts","ml":"machine-learning","deep-neural-networks":"deep-learning",
 "android-app":"android","android-application":"android","flutter-apps":"flutter","security-tools":"security",
 "opensource":"open-source","tool":"tools","command-line":"cli","command-line-tool":"cli","js":"javascript",
 "neovim-plugin":"neovim","docker-image":"docker","dockerfile":"docker","rest":"rest-api","nuxt":"vue","wasm":"webassembly"}
# 除外: プログラミング言語・メタなtopic (地図の意味が薄い) と、攻撃系・センシティブなtopic (提案に見えるのを避ける)
LANG = set("python javascript typescript go java php rust swift kotlin cpp c csharp ruby lua dart r scala elixir haskell clojure julia objective-c matlab bash shell powershell solidity html css es6 zsh rstats".split())
META = set("hacktoberfest hacktoberfest-accepted hacktoberfest2020 hacktoberfest2021 hacktoberfest2022 hacktoberfest2023 awesome awesome-list curated-list open-source free list example template tutorial github-config resources tools library app script programming language learning lightweight generator package boilerplate component extension client server data image web website webapp integration configuration config".split())
# 組織的なスパム網: スターを買った大量のアカウントが、同じ宣伝用topicを付けたリポジトリを量産している。
# このtopicを持つリポジトリは集計から丸ごと外す（2026-12 の初版で約2,600件が上位300に入り込んでいた）。
SPAM = set("ai-api-gateway apimart apimart-en".split())
SENSITIVE = set("hacking hack hacking-tool osint malware malware-analysis malware-research exploit cheat pentesting penetration-testing nsfw".split())


# 自明な組の手入れ（kinds.py が使う）。機械の判定に、人が足したり外したりする。
# TRIVIAL: 機械が見落とした、一緒にあって当然の組（言い換え・道具とその部品など）
TRIVIAL = [
    ("openapi", "swagger"), ("vim", "neovim"), ("tensorflow", "keras"), ("algorithms", "data-structures"),
    ("pandas", "numpy"), ("gpu", "cuda"), ("ethereum", "smart-contracts"), ("blockchain", "smart-contracts"),
    ("arduino", "esp8266"), ("arduino", "esp32"), ("esp32", "esp8266"), ("home-assistant", "home-automation"),
    ("deep-learning", "neural-network"), ("machine-learning", "deep-learning"), ("scraper", "crawler"),
    # DeepSeek Harness（2026年8月公開）の公式プラグイン用topic。プラグインと本体なので一緒にあって当然
    ("dsh-plugin", "deepseek-harness"), ("dsh-plugin", "deepseek"), ("deepseek-harness", "deepseek"),
]
# NOT_TRIVIAL: 名前の規則に引っかかるが、別物として地図に残したい組
NOT_TRIVIAL = [
    ("react", "react-native"),
]

DROP = LANG | META | SENSITIVE


def clean(topics):
    """リポジトリのtopic一覧を、名寄せと除外を済ませた集合にする。スパム網のリポジトリなら None を返す。"""
    if SPAM & set(topics):
        return None
    return {t for t in (MERGE.get(x, x) for x in topics) if t not in DROP}
