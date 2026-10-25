import json
import os
import time
import urllib.request
from datetime import date, timedelta
from pathlib import Path
from ryanair import Ryanair

# ================= AYARLAR =================
NTFY_KONU = os.environ.get("NTFY_KONU")

# Lublin'e yaklaşık 4-5 saat mesafedeki havalimanları
KALKIS_HAVALIMANLARI = ["LUZ", "WMI", "WAW", "RZE", "KRK", "KTW", "LCJ"]

# Her grup için: hangi ülkeler, dönüş gidişten kaç gün sonra olabilir
GRUPLAR = [
    {"ad": "Kısa (1-2 gün)",
     "ulkeler": ["Denmark", "Sweden", "Norway"],
     "donus_en_az": 0, "donus_en_cok": 1},
    {"ad": "Uzun (3-4 gün)",
     "ulkeler": ["Spain", "Portugal", "Germany", "Iceland", "Belgium"],
     "donus_en_az": 2, "donus_en_cok": 3},
]
ONCELIKLI_ULKELER = ["Belgium"]  # Brugge/Gent için Charleroi

GIDIS_EN_GEC = "10:00"   # gidiş uçağı en geç bu saatte kalksın
DONUS_EN_ERKEN = "18:00" # dönüş uçağı en erken bu saatte kalksın

BASLANGIC = date(2026, 11, 1)
BITIS = date(2026, 12, 31)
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
        for grup in GRUPLAR:
            try:
                geziler = api.get_cheapest_return_flights(
                    kod,
                    gun, gun,
                    gun + timedelta(days=grup["donus_en_az"]),
                    gun + timedelta(days=grup["donus_en_cok"]),
                    outbound_departure_time_from="00:00",
                    outbound_departure_time_to=GIDIS_EN_GEC,
                    inbound_departure_time_from=DONUS_EN_ERKEN,
                    inbound_departure_time_to="23:59",
                    max_price=MAX_FIYAT,
                )
            except Exception as hata:
                print(f"  {kod} / {grup['ad']}: hata ({hata})")
                continue

            for g in geziler:
                if ulke(g.outbound.destinationFull) in grup["ulkeler"] and g.totalPrice <= MAX_FIYAT:
                    anahtar = (g.outbound.flightNumber, g.outbound.departureTime,
                               g.inbound.flightNumber, g.inbound.departureTime)
                    bulunanlar[anahtar] = g
            time.sleep(0.4)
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

yeniler = []
for g in sonuclar:
    anahtar = gezi_anahtari(g)
    eski = hafiza.get(anahtar)
    if eski is None:
        yeniler.append((g, None))
    elif g.totalPrice < eski["fiyat"]:
        yeniler.append((g, eski["fiyat"]))
    hafiza[anahtar] = {"fiyat": g.totalPrice,
                       "tarih": f"{g.outbound.departureTime:%Y-%m-%d}"}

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

print(f"\nToplam {len(sonuclar)} gezi, bunlardan {len(bloklar)} tanesi yeni ya da
