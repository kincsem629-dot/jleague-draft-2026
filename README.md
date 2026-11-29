# Jリーグ ドラフトゲーム 2026/27

4人でドラフトしたJ1クラブのポイントを自動計算し、ダッシュボードで表示する。

## 構成

| パス | 内容 |
|---|---|
| `config/league.json` | プレイヤー、保有クラブ、ドラフト履歴 |
| `config/awards.json` | アシスト王・MVP・新人賞の受賞チーム（シーズン終了後に手入力） |
| `scripts/update.py` | 試合結果を取得してポイントを計算し、`docs/data/data.json` を書き出す |
| `docs/index.html` | ダッシュボード（GitHub Pages で公開） |
| `.github/workflows/update.yml` | 1日6回 `update.py` を実行し、結果が変わっていればコミットする |

## データの取得元

- J1・ルヴァンカップの日程と結果：J.LEAGUE Data Site（日程・結果）
- J1の得点ランキングと反則ポイント：J.LEAGUE Data Site（得点順位表・反則ポイント）
- 天皇杯：JFA公式サイトの第106回大会の日程JSON

## 表彰ポイントの扱い

- J1最多得点・最少失点・得点王・最少反則ポイントは自動で判定する。J1の全380試合が終わるまでは「暫定」として表示し、ポイントには加算しない。
- アシスト王・MVP・新人賞は `config/awards.json` に受賞者の在籍チーム（略称）を書くと確定し、ポイントに加算される。

```json
{ "assist_king": ["鹿島"], "mvp": ["町田"], "rookie": ["広島"] }
```

## 手元での実行

```bash
pip3 install -r requirements.txt
python3 scripts/update.py
python3 -m http.server 8000 --directory docs
```

## GitHub での公開手順

1. GitHub に公開リポジトリを作り、このフォルダの中身を push する。
2. リポジトリの Settings → Pages で、Source を「Deploy from a branch」、Branch を `main` の `/docs` にする。
3. Settings → Actions → General の Workflow permissions を「Read and write permissions」にする。
4. Actions タブで「ポイント更新」を一度手動実行（Run workflow）して動作を確認する。
