#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
布林爆量點火 + 蓄勢觀察名單  （依方法論 v2 的兩階段定義）

兩支獨立篩選：
  ① 蓄勢觀察（發動前）：貼月線、量縮橫盤、營收強 → 候選池，等它跳到②才進。
  ② 布林爆量點火（發動當天）：量爆>2倍、突破布林上軌、多頭排列、離月線≤15%、族群共振。

用法：
  python ignition_watch.py                # 用最新交易日
  python ignition_watch.py 2026-11-13      # 指定日期（可回測當天的名單）

資料來源：data/history.csv.gz, data/stock_list.csv, data/extras/revenue.csv
本程式為分析工具，非投資建議。
"""
from __future__ import annotations
import sys, os
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # repo 根目錄
DATA = os.path.join(ROOT, "data")

# ---- 參數（對應方法論 v2）----
VOL_SPIKE   = 2.0    # ② 爆量：今量 / 20日均量
G20_FIRE_MAX= 15.0   # ② 點火位階上限：離月線 ≤ 15%
G20_FLY     = 20.0   # 離月線 > 20% 視為已飛天，剔除
COIL_AMP    = 22.0   # ① 蓄勢：近20日振幅 < 22%（橫盤收斂）
COIL_G20_LO, COIL_G20_HI = -4.0, 9.0   # ① 蓄勢：離月線 -4~+9%
MIN_V20     = 200_000   # 20日均量門檻（股），約 200 張；太小的追不到、滑價大
REV_FIRE    = 0.0    # ② 營收年增 > 0
REV_COIL    = 30.0   # ① 營收年增 > 30%
RESONANCE_N = 3      # 族群共振：同細產業同天發動 ≥ 3 檔


def load():
    h = pd.read_csv(os.path.join(DATA, "history.csv.gz"), dtype={"code": str})
    h = h[h.code.str.len() == 4]
    names = pd.read_csv(os.path.join(DATA, "stock_list.csv"), dtype={"code": str}).set_index("code")
    try:
        rv = pd.read_csv(os.path.join(DATA, "extras", "revenue.csv"), dtype={"code": str}).set_index("code")
        yoy = rv["rev_yoy"]
    except Exception:
        yoy = pd.Series(dtype=float)
    return h, names, yoy


def panels(h):
    C = h.pivot(index="date", columns="code", values="close")
    O = h.pivot(index="date", columns="code", values="open")
    Hi = h.pivot(index="date", columns="code", values="high")
    Lo = h.pivot(index="date", columns="code", values="low")
    V = h.pivot(index="date", columns="code", values="volume")
    return C, O, Hi, Lo, V


def run(asof=None):
    h, names, yoy = load()
    C, O, Hi, Lo, V = panels(h)
    dates = list(C.index)
    if asof is None:
        asof = dates[-1]
    if asof not in dates:
        print(f"找不到日期 {asof}，最新為 {dates[-1]}"); return
    i = dates.index(asof)

    def row(p): return p.iloc[i]
    m5  = C.rolling(5).mean();  m10 = C.rolling(10).mean()
    m20 = C.rolling(20).mean(); m60 = C.rolling(60).mean(); m200 = C.rolling(200).mean()
    v20 = V.rolling(20).mean()
    sd  = C.rolling(20).std(); ub = m20 + 2*sd
    amp20 = (Hi.rolling(20).max() - Lo.rolling(20).min()) / C * 100

    cl, pv = row(C), C.iloc[i-1]
    chg = (cl / pv - 1) * 100
    g20 = (cl / row(m20) - 1) * 100           # 離月線
    life = (cl / row(m200) - 1) * 100         # 離生命線
    volx = row(V) / row(v20)                  # 量 / 20日均量
    bull = (cl > row(m5)) & (row(m5) > row(m20)) & (row(m20) > row(m60))   # 多頭排列
    br_up = cl > row(ub)                      # 突破布林上軌
    br_prev_narrow = row(ub) - row(m20+2*sd) if False else True  # 占位
    liq = row(v20) > MIN_V20
    rv_ = yoy.reindex(C.columns)
    ind = names.industry.reindex(C.columns)

    # ===== ② 布林爆量點火（發動當天）=====
    rev_ok_fire = (rv_ > REV_FIRE) | rv_.isna()   # 營收缺漏不剔除，只排除明確衰退
    fire = (volx > VOL_SPIKE) & br_up & bull & (g20 <= G20_FIRE_MAX) & liq & rev_ok_fire
    fire = fire.fillna(False)
    fire_codes = [c for c in C.columns if fire.get(c, False)]
    # 族群共振：同細產業(用 industry) 當天發動(漲>5%且量>1.5倍)家數
    hot = (chg > 5) & (row(V) > row(v20) * 1.5) & liq
    hot = hot.fillna(False)
    sector_hot = {}
    for c in C.columns:
        if hot.get(c, False):
            sector_hot.setdefault(ind.get(c), 0)
            sector_hot[ind.get(c)] = sector_hot[ind.get(c)] + 1

    print(f"=== 資料日 {asof} ===\n")
    print(f"【② 布林爆量點火（發動當天＝進場訊號）】{len(fire_codes)} 檔")
    print(f"  條件：量>{VOL_SPIKE}倍 + 突破布林上軌 + 多頭排列 + 離月線≤{G20_FIRE_MAX:.0f}% + 營收>0")
    rows = sorted(fire_codes, key=lambda c: g20.get(c, 99))
    for c in rows:
        reso = sector_hot.get(ind.get(c), 0)
        tag = f" ★族群共振({ind.get(c)} {reso}檔同發動)" if reso >= RESONANCE_N else ""
        y = rv_.get(c, np.nan)
        print(f"   {c} {names.name.get(c)} 收{cl[c]:.1f} {chg[c]:+.0f}% 量{volx[c]:.1f}倍 離月線{g20[c]:+.0f}% "
              f"離生命線{life[c]:+.0f}% 營收{('%+.0f%%'%y) if not pd.isna(y) else '—'}{tag}")

    print(f"\n  今日族群點火熱度（同產業漲>5%且帶量家數，≥{RESONANCE_N}=族群共振）:")
    for s, n in sorted(sector_hot.items(), key=lambda x: -x[1]):
        if n >= 2 and s:
            print(f"    {s}: {n} 檔")

    # ===== ① 蓄勢觀察（發動前）=====
    coil = ((cl > row(m200)) & (g20.between(COIL_G20_LO, COIL_G20_HI)) &
            (row(amp20) < COIL_AMP) & (row(V) < row(v20)) & liq & (rv_ > REV_COIL))
    coil = coil.fillna(False)
    coil_codes = sorted([c for c in C.columns if coil.get(c, False)],
                        key=lambda c: -(rv_.get(c, 0) if not pd.isna(rv_.get(c, np.nan)) else 0))
    print(f"\n【① 蓄勢觀察名單（發動前＝候選池，等它跳到②才進）】{len(coil_codes)} 檔")
    print(f"  條件：站生命線 + 貼月線({COIL_G20_LO:.0f}~+{COIL_G20_HI:.0f}%) + 20日振幅<{COIL_AMP:.0f}% + 量縮 + 營收>{REV_COIL:.0f}%")
    # 按族群分組顯示（族群氛圍）
    byind = {}
    for c in coil_codes:
        byind.setdefault(ind.get(c), []).append(c)
    for s in sorted(byind, key=lambda x: -len(byind[x])):
        print(f"  ▶ {s}")
        for c in byind[s][:6]:
            y = rv_.get(c, np.nan)
            print(f"     {c} {names.name.get(c)} 收{cl[c]:.1f} 離月線{g20[c]:+.0f}% 離生命線{life[c]:+.0f}% "
                  f"振幅{row(amp20)[c]:.0f}% 量{volx[c]:.1f}倍 營收{('%+.0f%%'%y) if not pd.isna(y) else '—'}")

    print("\n（本程式為分析工具，非投資建議。）")


if __name__ == "__main__":
    run(sys.argv[1] if len(sys.argv) > 1 else None)
