import json
import os
import time
import urllib.request
from datetime import date, timedelta
from pathlib import Path
from ryanair import Ryanair

# ================= AYARLAR =================
NTFY_KONU = os.environ.get("NTFY_KONU")  # GitHub secret'tan geliyor

# Lublin'e yaklaşık 4-5 saat mesafedeki havalimanları
KALKIS_HAVALIMANLARI = ["LUZ", "WMI", "WAW", "RZE", "KRK", "KTW", "LCJ"]

ULKELER = ["Spain", "Portugal", "Germany", "Iceland", "Denmark", "Norway", "Belgium"]
ONCELIKLI_ULKELER = ["Belgium"]  # Brugge/Gent için Charleroi

BASLANGIC = date(2026, 11, 1)
BITIS = date(2026, 12, 31)
DONUS_EN_AZ = 2      # gidişten en az kaç gün sonra dönüş
DONUS_EN_COK = 3     # gidişten en fazla kaç gün sonra dönüş
MAX_FIYAT = 80       # gidiş-dönüş toplam, EUR
HER_YERDEN_MAX = 3   # her destinasyondan en fazla kaç seçenek

HAFIZA_DOSYASI = Path("bildirilenler.json")
# ===========================================


def ulke(tam_ad):
    return tam_ad.split(", ")[-1]   # "Brussels Charleroi, Belgium" -> "Belgium"


def sehir(tam_ad):
    return tam_ad.split(", ")[0]    # "Brussels Charleroi, Belgium" -> "Brussels Charleroi"


# ---------- 1. Tara ----------
api = Ryanair(currency="EUR")
bulunanlar = {}

gun = max(BASLANGIC, date.today() + timedelta(days=1))
while gun <= BITIS:
    print(f"Taranıyor: {gun}")
    for kod in KALKIS_HAVALIMANLARI:
        try:
            geziler = api.get_cheapest_return_flights(
                kod,
                gun, gun,
                gun + timedelta(days=DONUS_EN_AZ), gun + timedelta(days=DONUS_EN_COK),
            )
        except Exception as hata:
            print(f"  {kod}: hata ({hata})")
            continue

        for g in geziler:
            if ulke(g.outbound.destinationFull) in ULKELER and g.totalPrice <= MAX_FIYAT:
                anahtar = (g.outbound.flightNumber, g.outbound.departureTime,
                           g.inbound.flightNumber, g.inbound.departureTime)
                bulunanlar[anahtar] = g
        time.sleep(0.5)
    gun += timedelta(days=1)


# ---------- 2. Sırala, her yerden en fazla 3 tane al ----------
def sira(g):
    oncelikli = ulke(g.outbound.destinationFull) in ONCELIKLI_ULKELER
    return (not oncelikli, g.totalPrice)

sayac = {}
sonuclar = []
for g in sorted(bulunanlar.values(), key=sira):
    yer = g.outbound.destinationFull
    if sayac.get(yer, 0) < HER_YERDEN_MAX:
        sonuclar.append(g)
        sayac[yer] = sayac.get(yer, 0) + 1


# ---------- 3. Hafızayla karşılaştır ----------
if HAFIZA_DOSYASI.exists():
    hafiza = json.loads(HAFIZA_DOSYASI.read_text(encoding="utf-8"))
else:
    hafiza = {}

def gezi_anahtari(g):
    return (f"{g.outbound.flightNumber}_{g.outbound.departureTime:%Y-%m-%dT%H:%M}_"
            f"{g.inbound.flightNumber}_{g.inbound.departureTime:%Y-%m-%dT%H:%M}")

yeniler = []  # (gezi, eski_fiyat) çiftleri; eski_fiyat None ise tamamen yeni
for g in sonuclar:
    anahtar = gezi_anahtari(g)
    eski = hafiza.get(anahtar)
    if eski is None:
        yeniler.append((g, None))
    elif g.totalPrice < eski["fiyat"]:
        yeniler.append((g, eski["fiyat"]))
    hafiza[anahtar] = {"fiyat": g.totalPrice,
                       "tarih": f"{g.outbound.departureTime:%Y-%m-%d}"}

# Tarihi geçmiş gezileri hafızadan sil
bugun = date.today().isoformat()
hafiza = {k: v for k, v in hafiza.items() if v["tarih"] >= bugun}
HAFIZA_DOSYASI.write_text(json.dumps(hafiza, indent=2), encoding="utf-8")


# ---------- 4. Bildirim ----------
bloklar = []
for g, eski_fiyat in yeniler:
    git, don = g.outbound, g.inbound
    yildiz = "⭐ " if ulke(git.destinationFull) in ONCELIKLI_ULKELER else ""
    if eski_fiyat is None:
        fiyat = f"{g.totalPrice:.0f} €"
    else:
        fiyat = f"{g.totalPrice:.0f} € (önce {eski_fiyat:.0f} €) 📉"
    bloklar.append(
        f"{yildiz}{sehir(git.destinationFull)} - {fiyat}\n"
        f"Gidiş: {sehir(git.originFull)} ({git.origin}) → {sehir(git.destinationFull)} ({git.destination})  {git.departureTime:%d.%m %H:%M}\n"
        f"Dönüş: {sehir(don.originFull)} ({don.origin}) → {sehir(don.destinationFull)} ({don.destination})  {don.departureTime:%d.%m %H:%M}"
    )

print(f"\nToplam {len(sonuclar)} gezi, bunlardan {len(bloklar)} tanesi yeni ya da ucuzlamış.\n")
print("\n\n".join(bloklar))

if bloklar and NTFY_KONU:
    istek = urllib.request.Request(
        f"https://ntfy.sh/{NTFY_KONU}",
        data="\n\n".join(bloklar[:15]).encode("utf-8"),
        headers={"Title": f"{len(bloklar)} yeni ucuz gezi", "Tags": "airplane"},
    )
    urllib.request.urlopen(istek)
    print("\nTelefona gönderildi.")
elif not bloklar:
    print("Yeni bir şey yok, bildirim gönderilmedi.")
