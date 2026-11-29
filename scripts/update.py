"""J1・ルヴァンカップ・天皇杯の結果を取得し、ドラフトゲームのポイントを計算して docs/data/data.json に書き出す。"""

import json
import re
import sys
import time
import unicodedata
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config"
OUT = ROOT / "docs" / "data" / "data.json"

JST = timezone(timedelta(hours=9))
SEASON_YEAR = "2026"  # データサイト上の 2026/27 シーズン
J1_COMPETITION_ID = "725"  # 2026/27 明治安田Ｊ１リーグ（反則ポイント・得点順位表で使用）

DATA_SITE = "https://data.j-league.or.jp"
URL_J1 = f"{DATA_SITE}/SFMS01/search?competition_years={SEASON_YEAR}&competition_frame_ids=1"
URL_LEVAIN = f"{DATA_SITE}/SFMS01/search?competition_years={SEASON_YEAR}&competition_frame_ids=11"
URL_FOUL = f"{DATA_SITE}/SFRT07/search?competition_year={SEASON_YEAR}&competition_id={J1_COMPETITION_ID}"
URL_SCORERS = (
    f"{DATA_SITE}/SFRT09/search?competition_year_id={SEASON_YEAR}"
    f"&competition_id=1&sub_competition_id={J1_COMPETITION_ID}&section_id=0"
)
URL_EMPEROR = "https://www.jfa.jp/match/emperorscup_2026/match/schedule.json"

LEVAIN_STAGES = ["1回戦", "2回戦", "3回戦", "4回戦", "準々決勝", "準決勝", "決勝"]
LEVAIN_PRIME = {"準々決勝", "準決勝", "決勝"}
EMPEROR_STAGES = ["1回戦", "2回戦", "3回戦", "ラウンド16", "準々決勝", "準決勝", "決勝戦"]

# 正式名称（NFKC 正規化後）→ ゲーム内で使う略称
FULL_NAMES = {
    "鹿島アントラーズ": "鹿島",
    "柏レイソル": "柏",
    "浦和レッズ": "浦和",
    "FC東京": "FC東京",
    "東京ヴェルディ": "東京V",
    "FC町田ゼルビア": "町田",
    "川崎フロンターレ": "川崎F",
    "横浜F・マリノス": "横浜FM",
    "清水エスパルス": "清水",
    "名古屋グランパス": "名古屋",
    "京都サンガF.C.": "京都",
    "ガンバ大阪": "G大阪",
    "セレッソ大阪": "C大阪",
    "ヴィッセル神戸": "神戸",
    "ファジアーノ岡山": "岡山",
    "サンフレッチェ広島": "広島",
    "アビスパ福岡": "福岡",
    "V・ファーレン長崎": "長崎",
    "水戸ホーリーホック": "水戸",
    "ジェフユナイテッド千葉": "千葉",
}

AWARD_LABELS = {
    "most_goals": "J1最多得点",
    "fewest_conceded": "J1最少失点",
    "top_scorer": "得点王在籍",
    "assist_king": "アシスト王在籍",
    "fair_play": "最少反則ポイント",
    "mvp": "MVP在籍",
    "rookie": "新人賞在籍",
}
AWARD_POINTS = 3

session = requests.Session()
session.headers["User-Agent"] = "Mozilla/5.0 (jleague-draft-game points updater)"


def fetch(url):
    for attempt in range(3):
        try:
            r = session.get(url, timeout=30)
            r.raise_for_status()
            r.encoding = r.apparent_encoding if "jfa.jp" not in url else "utf-8"
            return r.text
        except requests.RequestException:
            if attempt == 2:
                raise
            time.sleep(5)


def norm(s):
    return unicodedata.normalize("NFKC", s or "").replace("　", " ").strip()


def short_name(name):
    n = norm(name)
    return FULL_NAMES.get(n, n)


def parse_score(text):
    m = re.match(r"(\d+)-(\d+)(?:\s*\(PK(\d+)-(\d+)\))?", norm(text))
    if not m:
        return None, None, None
    hs, as_, hp, ap = m.groups()
    pk = [int(hp), int(ap)] if hp is not None else None
    return int(hs), int(as_), pk


def parse_data_site_date(text):
    m = re.match(r"(\d{2})/(\d{2})/(\d{2})", norm(text))
    return f"20{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else None


def fetch_data_site_matches(url, comp):
    soup = BeautifulSoup(fetch(url), "html.parser")
    table = soup.find("table", class_="search-table")
    matches = []
    for tr in table.find_all("tr")[1:]:
        c = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
        if len(c) < 9:
            continue
        hs, as_, pk = parse_score(c[6])
        section = norm(c[2])
        matches.append({
            "comp": comp,
            "section": section,
            "date": parse_data_site_date(c[3]),
            "time": norm(c[4]),
            "home": short_name(c[5]),
            "away": short_name(c[7]),
            "hs": hs,
            "as": as_,
            "pk": pk,
            "venue": norm(c[8]),
            "done": hs is not None,
        })
    return matches


def j1_section_number(section):
    m = re.match(r"第(\d+)節", section)
    return int(m.group(1)) if m else None


def levain_stage(section):
    for st in sorted(LEVAIN_STAGES, key=len, reverse=True):
        if section.startswith(st):
            return st
    return None


def fetch_emperor_matches():
    data = json.loads(fetch(URL_EMPEROR))
    matches = []
    for m in data["matchScheduleList"]["matchSchedule"]:
        s = m.get("score") or {}
        done = m.get("matchStatus") == "試合終了"
        hs = int(s["homeScore"]) if done and s.get("homeScore", "").isdigit() else None
        as_ = int(s["awayScore"]) if done and s.get("awayScore", "").isdigit() else None
        pk = None
        if done and s.get("homePKScore") and s.get("awayPKScore"):
            pk = [int(s["homePKScore"]), int(s["awayPKScore"])]
        winner = None
        if done:
            if s.get("homeWinFlag"):
                winner = "home"
            elif s.get("awayWinFlag"):
                winner = "away"
        matches.append({
            "comp": "天皇杯",
            "section": norm(m["matchTypeName"]),
            "stage": norm(m["matchTypeName"]),
            "no": m.get("matchNumber"),
            "date": m["matchDate"].replace("/", "-"),
            "time": m.get("matchTime", ""),
            "home": short_name(m["homeTeamName"]),
            "away": short_name(m["awayTeamName"]),
            "hs": hs,
            "as": as_,
            "pk": pk,
            "venue": norm(m.get("venue")),
            "done": done,
            "winner": winner,
        })
    return matches


def fetch_foul_points():
    soup = BeautifulSoup(fetch(URL_FOUL), "html.parser")
    rows = {}
    for tr in soup.find("table").find_all("tr")[1:]:
        c = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
        if len(c) >= 3 and re.match(r"-?\d+$", c[2]):
            rows[short_name(c[0])] = int(c[2])
    return rows


def fetch_scorers():
    soup = BeautifulSoup(fetch(URL_SCORERS), "html.parser")
    out = []
    for tr in soup.find("table").find_all("tr")[1:]:
        c = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
        if len(c) >= 4 and c[0].isdigit() and c[3].isdigit():
            out.append({"rank": int(c[0]), "player": norm(c[1]), "team": short_name(c[2]), "goals": int(c[3])})
    return out


def levain_ties(matches):
    """ステージごとに対戦カードをまとめ、勝ち上がったチームを判定する。"""
    by_stage = defaultdict(lambda: defaultdict(list))
    for m in matches:
        st = levain_stage(m["section"])
        if st:
            m["stage"] = st
            by_stage[st][frozenset([m["home"], m["away"]])].append(m)

    ties = []
    for i, st in enumerate(LEVAIN_STAGES):
        later = set()
        for st2 in LEVAIN_STAGES[i + 1:]:
            for key in by_stage.get(st2, {}):
                later |= key
        for key, legs in by_stage.get(st, {}).items():
            legs.sort(key=lambda m: (m["date"] or "", m["time"]))
            teams = sorted(key)
            two_leg = any("第1戦" in m["section"] or "第2戦" in m["section"] for m in legs)
            winner = None
            advanced = [t for t in teams if t in later]
            if len(advanced) == 1:
                winner = advanced[0]
            elif all(m["done"] for m in legs) and (len(legs) == 2 or not two_leg):
                agg = defaultdict(int)
                for m in legs:
                    agg[m["home"]] += m["hs"]
                    agg[m["away"]] += m["as"]
                a, b = teams
                if agg[a] != agg[b]:
                    winner = a if agg[a] > agg[b] else b
                elif legs[-1]["pk"]:
                    last = legs[-1]
                    winner = last["home"] if last["pk"][0] > last["pk"][1] else last["away"]
            if winner:
                ties.append({
                    "stage": st,
                    "winner": winner,
                    "loser": teams[0] if teams[1] == winner else teams[1],
                    "date": legs[-1]["date"],
                })
    return ties


def rank_extreme(values, pick):
    """values: {team: number}。最大（pick=max）または最小のチームを全て返す。"""
    if not values:
        return []
    target = pick(values.values())
    return sorted(t for t, v in values.items() if v == target)


def main():
    league = json.loads((CONFIG / "league.json").read_text(encoding="utf-8"))
    manual_awards = json.loads((CONFIG / "awards.json").read_text(encoding="utf-8"))

    owner = {t: p["name"] for p in league["players"] for t in p["teams"]}
    team_order = {t: i for i, t in enumerate(owner)}  # 同点時の並びを毎回同じにする
    j1_teams = set(owner)

    j1 = fetch_data_site_matches(URL_J1, "J1")
    levain = fetch_data_site_matches(URL_LEVAIN, "ルヴァン")
    emperor = fetch_emperor_matches()
    fouls = fetch_foul_points()
    scorers = fetch_scorers()

    unknown = {m[s] for m in j1 for s in ("home", "away")} - j1_teams
    if unknown:
        sys.exit(f"J1日程にロースター外のチーム名があります: {sorted(unknown)}")

    events = []  # {date, team, comp, pts, reason}
    clubs = {t: {
        "team": t, "owner": owner[t],
        "league": {"pts": 0, "played": 0, "w": 0, "d": 0, "l": 0, "gf": 0, "ga": 0},
        "levain": {"pts": 0, "status": "", "log": []},
        "emperor": {"pts": 0, "status": "", "log": []},
        "awards": [], "awards_pts": 0,
    } for t in owner}

    # J1 勝ち点
    for m in j1:
        m["round"] = j1_section_number(m["section"])
        if not m["done"]:
            continue
        for side, opp, gf, ga in (("home", "away", m["hs"], m["as"]), ("away", "home", m["as"], m["hs"])):
            t = m[side]
            lg = clubs[t]["league"]
            lg["played"] += 1
            lg["gf"] += gf
            lg["ga"] += ga
            pts = 3 if gf > ga else 1 if gf == ga else 0
            lg["w" if gf > ga else "d" if gf == ga else "l"] += 1
            lg["pts"] += pts
            if pts:
                events.append({"date": m["date"], "team": t, "comp": "J1", "pts": pts,
                               "reason": f"J1 第{m['round']}節 vs {m[opp]}"})

    # ルヴァンカップ：準々決勝以降は勝つごとに +2、4回戦までの敗退は -3
    for tie in levain_ties(levain):
        st = tie["stage"]
        w, l = tie["winner"], tie["loser"]
        if st in LEVAIN_PRIME:
            if w in clubs:
                clubs[w]["levain"]["pts"] += 2
                clubs[w]["levain"]["log"].append(f"{st} 勝利 +2")
                events.append({"date": tie["date"], "team": w, "comp": "ルヴァン", "pts": 2,
                               "reason": f"ルヴァン {st} 勝ち抜け（vs {l}）"})
        elif l in clubs:
            clubs[l]["levain"]["pts"] -= 3
            clubs[l]["levain"]["log"].append(f"{st} 敗退 -3")
            events.append({"date": tie["date"], "team": l, "comp": "ルヴァン", "pts": -3,
                           "reason": f"ルヴァン {st} 敗退（vs {w}）"})
        if l in clubs:
            clubs[l]["levain"]["status"] = f"{st}敗退"
        if w in clubs and st == "決勝":
            clubs[w]["levain"]["status"] = "優勝"

    # 天皇杯：3回戦以降は勝つごとに +2、2回戦敗退は -3
    for m in emperor:
        if not m["done"] or not m["winner"]:
            continue
        w = m[m["winner"]]
        l = m["away" if m["winner"] == "home" else "home"]
        st = m["stage"]
        idx = EMPEROR_STAGES.index(st) if st in EMPEROR_STAGES else -1
        if idx >= EMPEROR_STAGES.index("3回戦") and w in clubs:
            clubs[w]["emperor"]["pts"] += 2
            clubs[w]["emperor"]["log"].append(f"{st} 勝利 +2")
            events.append({"date": m["date"], "team": w, "comp": "天皇杯", "pts": 2,
                           "reason": f"天皇杯 {st} 勝利（vs {l}）"})
        if st == "2回戦" and l in clubs:
            clubs[l]["emperor"]["pts"] -= 3
            clubs[l]["emperor"]["log"].append("2回戦 敗退 -3")
            events.append({"date": m["date"], "team": l, "comp": "天皇杯", "pts": -3,
                           "reason": f"天皇杯 2回戦 敗退（vs {w}）"})
        if l in clubs:
            clubs[l]["emperor"]["status"] = f"{st}敗退"
        if w in clubs and st == "決勝戦":
            clubs[w]["emperor"]["status"] = "優勝"

    for c in clubs.values():
        for key in ("levain", "emperor"):
            if not c[key]["status"]:
                c[key]["status"] = "勝ち残り"

    # 個人賞・チーム賞
    j1_total = len(j1)
    j1_done = sum(1 for m in j1 if m["done"])
    season_complete = j1_total > 0 and j1_done == j1_total
    season_end_date = max((m["date"] for m in j1 if m["date"]), default=None)

    top_scorers = [s for s in scorers if s["rank"] == 1]
    awards = [
        {"key": "most_goals", "teams": rank_extreme({t: c["league"]["gf"] for t, c in clubs.items()}, max),
         "detail": f"{max(c['league']['gf'] for c in clubs.values())}得点", "final": season_complete},
        {"key": "fewest_conceded", "teams": rank_extreme({t: c["league"]["ga"] for t, c in clubs.items()}, min),
         "detail": f"{min(c['league']['ga'] for c in clubs.values())}失点", "final": season_complete},
        {"key": "top_scorer", "teams": sorted({s["team"] for s in top_scorers}),
         "detail": "、".join(f"{s['player']}（{s['team']}・{s['goals']}点）" for s in top_scorers),
         "final": season_complete},
        {"key": "fair_play", "teams": rank_extreme({t: v for t, v in fouls.items() if t in clubs}, min),
         "detail": f"{min(fouls.values())}pt" if fouls else "", "final": season_complete},
    ]
    for key in ("assist_king", "mvp", "rookie"):
        teams = [short_name(t) for t in manual_awards.get(key, [])]
        awards.append({"key": key, "teams": teams, "detail": "シーズン終了後に確定" if not teams else "",
                       "final": bool(teams)})
    for a in awards:
        a["label"] = AWARD_LABELS[a["key"]]
        if not a["final"]:
            continue
        for t in a["teams"]:
            if t in clubs:
                clubs[t]["awards"].append(a["label"])
                clubs[t]["awards_pts"] += AWARD_POINTS
                events.append({"date": season_end_date, "team": t, "comp": "表彰", "pts": AWARD_POINTS,
                               "reason": a["label"]})

    for c in clubs.values():
        c["total"] = c["league"]["pts"] + c["levain"]["pts"] + c["emperor"]["pts"] + c["awards_pts"]

    # プレイヤー集計
    players = []
    for idx, p in enumerate(league["players"]):
        cs = [clubs[t] for t in p["teams"]]
        players.append({
            "name": p["name"], "index": idx, "teams": p["teams"],
            "league": sum(c["league"]["pts"] for c in cs),
            "levain": sum(c["levain"]["pts"] for c in cs),
            "emperor": sum(c["emperor"]["pts"] for c in cs),
            "awards": sum(c["awards_pts"] for c in cs),
            "total": sum(c["total"] for c in cs),
        })
    players.sort(key=lambda p: (-p["total"], p["index"]))
    for p in players:
        p["rank"] = 1 + sum(1 for q in players if q["total"] > p["total"])

    # 日付ごとの累計ポイント推移
    dates = sorted({e["date"] for e in events if e["date"]})
    daily = defaultdict(lambda: defaultdict(int))
    for e in events:
        daily[e["date"]][owner[e["team"]]] += e["pts"]
    history = {"dates": dates, "series": {}}
    for p in league["players"]:
        acc, series = 0, []
        for d in dates:
            acc += daily[d][p["name"]]
            series.append(acc)
        history["series"][p["name"]] = series

    # 日程・結果（J1 全試合、カップ戦は J1 クラブが関わる試合と決勝トーナメント）
    def keep_cup(m, prime_stages):
        return m["home"] in j1_teams or m["away"] in j1_teams or m.get("stage") in prime_stages

    schedule = []
    for m in j1 + [m for m in levain if keep_cup(m, LEVAIN_PRIME)] + \
            [m for m in emperor if keep_cup(m, {"ラウンド16", "準々決勝", "準決勝", "決勝戦"})]:
        schedule.append({k: m.get(k) for k in ("comp", "section", "date", "time", "home", "away",
                                               "hs", "as", "pk", "venue", "done")})
    schedule.sort(key=lambda m: (m["date"] or "9999", m["time"] or "", m["comp"], m["home"]))

    events.sort(key=lambda e: (e["date"] or "", team_order[e["team"]], e["reason"]))
    out = {
        "title": league["title"],
        "season": league["season"],
        "generated_at": datetime.now(JST).strftime("%Y-%m-%d %H:%M"),
        "progress": {"j1_done": j1_done, "j1_total": j1_total, "season_complete": season_complete},
        "players": players,
        "clubs": sorted(clubs.values(), key=lambda c: (-c["total"], team_order[c["team"]])),
        "awards": awards,
        "standings_j1": sorted(
            ({"team": t, "owner": owner[t], **c["league"], "gd": c["league"]["gf"] - c["league"]["ga"]}
             for t, c in clubs.items()),
            key=lambda r: (-r["pts"], -r["gd"], -r["gf"], team_order[r["team"]])),
        "fouls": fouls,
        "scorers": scorers[:10],
        "events": events,
        "history": history,
        "schedule": schedule,
        "draft": league["draft"],
        "draft_note": league.get("draft_note", ""),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"updated {OUT.relative_to(ROOT)}: J1 {j1_done}/{j1_total} matches, "
          + ", ".join(f"{p['name']} {p['total']}" for p in players))


if __name__ == "__main__":
    main()
