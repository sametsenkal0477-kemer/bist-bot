from bist_destek_direnc_bot import (
    HISSELER, gunluk_veri, anlik_fiyat, seviyeleri_bul, telegram_gonder,
)


def ozet():
    satirlar = []
    for hisse in HISSELER:
        try:
            df = gunluk_veri(hisse)
            if len(df) < 60:
                continue
            fiyat = anlik_fiyat(hisse, df["Close"].iloc[-1])
            sev = seviyeleri_bul(df)
            ust = sorted([x for x in sev if x[0] > fiyat])[:2]
            alt = sorted([x for x in sev if x[0] <= fiyat], reverse=True)[:2]
            d = ", ".join(f"{s:.2f} ({t}x)" for s, t in ust) or "yok"
            a = ", ".join(f"{s:.2f} ({t}x)" for s, t in alt) or "yok"
            satirlar.append(f"{hisse}: güncel {fiyat:.2f} TL\n  Direnç: {d}\n  Destek: {a}")
        except Exception as e:
            print(f"{hisse} hata: {e}")
    mesaj = "Günlük seviyeler (Midas'ta alarm kurmak için):\n\n"
    for s in satirlar:
        if len(mesaj) + len(s) > 3500:
            telegram_gonder(mesaj)
            mesaj = ""
        mesaj += s + "\n\n"
    if mesaj.strip():
        telegram_gonder(mesaj)


if __name__ == "__main__":
    ozet()
