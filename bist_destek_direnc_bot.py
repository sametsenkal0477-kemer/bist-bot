import os
import sys
import json
import time
import datetime as dt
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import yfinance as yf
import requests
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

# ================== AYARLAR ==================
HISSELER = ["THYAO", "GARAN", "ASELS", "EREGL", "BIMAS"]
YAKINLIK = 0.01
PENCERE = 10
TOLERANS = 0.015
MIN_DOKUNUS = 2
KONTROL_DK = 5
TOKEN = os.getenv("TELEGRAM_TOKEN")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")
DURUM_DOSYASI = "alarm_durumu.json"
TZ = ZoneInfo("Europe/Istanbul")
# =============================================


def gunluk_veri(hisse):
    df = yf.download(f"{hisse}.IS", period="1y", interval="1d",
                     auto_adjust=True, progress=False)
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    return df.dropna()


def anlik_fiyat(hisse, yedek):
    try:
        h = yf.Ticker(f"{hisse}.IS").history(period="1d", interval="5m")
        if not h.empty:
            return float(h["Close"].iloc[-1])
    except Exception:
        pass
    return float(yedek)


def seviyeleri_bul(df):
    hi, lo = df["High"].values, df["Low"].values
    noktalar = []
    for i in range(PENCERE, len(df) - PENCERE):
        if hi[i] == hi[i - PENCERE:i + PENCERE + 1].max():
            noktalar.append(hi[i])
        if lo[i] == lo[i - PENCERE:i + PENCERE + 1].min():
            noktalar.append(lo[i])
    noktalar.sort()
    kumeler = []
    for p in noktalar:
        if kumeler and abs(p - np.mean(kumeler[-1])) / np.mean(kumeler[-1]) < TOLERANS:
            kumeler[-1].append(p)
        else:
            kumeler.append([p])
    return [(float(np.mean(k)), len(k)) for k in kumeler if len(k) >= MIN_DOKUNUS]


def gecmis_sinyaller(df, seviyeler):
    al, sat = [], []
    for tarih, r in df.iterrows():
        for s, _ in seviyeler:
            if abs(r["Low"] - s) / s < 0.005 and r["Close"] > r["Open"] and r["Close"] > s:
                al.append((tarih, r["Close"]))
                break
            if abs(r["High"] - s) / s < 0.005 and r["Close"] < r["Open"] and r["Close"] < s:
                sat.append((tarih, r["Close"]))
                break
    return al, sat


def grafik_ciz(hisse, df, seviyeler, fiyat):
    d = df.iloc[-150:]
    al, sat = gecmis_sinyaller(d, seviyeler)
    fig, ax = plt.subplots(figsize=(11, 6))
    ax.plot(d.index, d["Close"], color="#1f2937", linewidth=1.4)
    for s, t in seviyeler:
        renk = "#16a34a" if s < fiyat else "#dc2626"
        ax.axhline(s, color=renk, linestyle="--", linewidth=1, alpha=0.8)
        ax.text(d.index[0], s, f" {s:.2f} ({t}x)", color=renk, va="bottom", fontsize=8)
    if al:
        ax.scatter(*zip(*al), marker="^", color="#16a34a", s=70, zorder=5, label="Alım bölgesi")
    if sat:
        ax.scatter(*zip(*sat), marker="v", color="#dc2626", s=70, zorder=5, label="Satım bölgesi")
    ax.axhline(fiyat, color="#2563eb", linewidth=1.2)
    ax.set_title(f"{hisse} - Güncel: {fiyat:.2f} TL  (yeşil=destek, kırmızı=direnç)")
    ax.legend(loc="upper left")
    ax.grid(alpha=0.2)
    yol = f"{hisse}.png"
    fig.tight_layout()
    fig.savefig(yol, dpi=110)
    plt.close(fig)
    return yol


def telegram_gonder(mesaj, resim=None):
    if not TOKEN or not CHAT_ID:
        print("[Telegram ayarlı değil]\n", mesaj, "\n")
        return
    base = f"https://api.telegram.org/bot{TOKEN}"
    if resim:
        with open(resim, "rb") as f:
            requests.post(f"{base}/sendPhoto",
                          data={"chat_id": CHAT_ID, "caption": mesaj},
                          files={"photo": f}, timeout=30)
    else:
        requests.post(f"{base}/sendMessage",
                      data={"chat_id": CHAT_ID, "text": mesaj}, timeout=30)


def durum_yukle():
    try:
        with open(DURUM_DOSYASI) as f:
            return json.load(f)
    except Exception:
        return {}


def durum_kaydet(d):
    with open(DURUM_DOSYASI, "w") as f:
        json.dump(d, f)


def alarmlari_bul(fiyat, dun_kapanis, seviyeler):
    sonuc = []
    for s, t in seviyeler:
        yakin = abs(fiyat - s) / s <= YAKINLIK
        if dun_kapanis <= s < fiyat:
            sonuc.append(("YUKARI KIRILIM (direnç aşıldı)", s, t))
        elif dun_kapanis >= s > fiyat:
            sonuc.append(("AŞAĞI KIRILIM (destek kırıldı)", s, t))
        elif yakin and s < fiyat:
            sonuc.append(("ALIM BÖLGESİ - desteğe yakın", s, t))
        elif yakin and s >= fiyat:
            sonuc.append(("SATIM BÖLGESİ - dirence yakın", s, t))
    return sonuc


def tara():
    durum = durum_yukle()
    bugun = dt.datetime.now(TZ).strftime("%Y-%m-%d")
    for hisse in HISSELER:
        try:
            df = gunluk_veri(hisse)
            if len(df) < 60:
                continue
            seviyeler = seviyeleri_bul(df)
            dun_kapanis = float(df["Close"].iloc[-2])
            fiyat = anlik_fiyat(hisse, df["Close"].iloc[-1])
            for tip, s, t in alarmlari_bul(fiyat, dun_kapanis, seviyeler):
                anahtar = f"{bugun}:{hisse}:{tip}:{round(s, 2)}"
                if durum.get(anahtar):
                    continue
                resim = grafik_ciz(hisse, df, seviyeler, fiyat)
                mesaj = (f"{hisse}: {tip}\n"
                         f"Seviye: {s:.2f} TL ({t} dokunuş)\n"
                         f"Güncel fiyat: {fiyat:.2f} TL")
                telegram_gonder(mesaj, resim)
                durum[anahtar] = True
        except Exception as e:
            print(f"{hisse} hata: {e}")
    durum_kaydet(durum)


def seans_acik():
    simdi = dt.datetime.now(TZ)
    return simdi.weekday() < 5 and dt.time(10, 0) <= simdi.time() <= dt.time(18, 10)


if __name__ == "__main__":
    if "--bir-kez" in sys.argv:
        tara()
    else:
        print("Bot başladı. Çıkmak için Ctrl+C.")
        while True:
            if seans_acik():
                tara()
            time.sleep(KONTROL_DK * 60)
