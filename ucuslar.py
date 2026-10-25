import os
import time
import urllib.request
from datetime import date, timedelta
from ryanair import Ryanair

# ================= AYARLAR =================
NTFY_KONU = os.environ["NTFY_KONU"]

# Lublin'e yaklaşık 4-5 saat mesafedeki havalimanları
KALKIS_HAVALIMANLARI = ["LUZ", "WMI", "WAW", "RZE", "KRK", "KTW", "LCJ"]

ULKELER = ["Spain", "Portugal", "Germany", "Iceland", "Denmark", "Norway", "Belgium"]
ONCELIKLI_ULKELER = ["Belgium"]  # Brugge/Gent için Charleroi

BASLANGIC = date(2026, 11, 1)
BITIS = date(2026, 12, 31)
DONUS_EN_AZ = 2   # gidişten en az kaç gün sonra dönüş
DONUS_EN_COK = 3  # gidişten en fazla kaç gün sonra dönüş
MAX_FIYAT = 70    # gidiş-dönüş toplam, EUR
# ===========================================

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
            ulke = g.outbound.destinationFull.split(", ")[-1]
            if ulke in ULKELER and g.totalPrice <= MAX_FIYAT:
                anahtar = (g.outbound.flightNumber, g.outbound.departureTime,
                           g.inbound.flightNumber, g.inbound.departureTime)
                bulunanlar[anahtar] = g
        time.sleep(0.5)  # siteyi boğmamak için kısa bekleme
    gun += timedelta(days=1)

# Önce Belçika, sonra fiyata göre sırala
def sira(g):
    oncelikli = g.outbound.destinationFull.split(", ")[-1] in ONCELIKLI_ULKELER
    return (not oncelikli, g.totalPrice)

sonuclar = sorted(bulunanlar.values(), key=sira)

def sehir(tam_ad):
    # "Brussels Charleroi, Belgium" -> "Brussels Charleroi"
    return tam_ad.split(", ")[0]

bloklar = []
for g in sonuclar:
    git = g.outbound
    don = g.inbound
    yildiz = "⭐ " if git.destinationFull.split(", ")[-1] in ONCELIKLI_ULKELER else ""
    blok = (
        f"{yildiz}{sehir(git.destinationFull)} - {g.totalPrice:.0f} €\n"
        f"Gidiş: {sehir(git.originFull)} ({git.origin}) → {sehir(git.destinationFull)} ({git.destination})  {git.departureTime:%d.%m %H:%M}\n"
        f"Dönüş: {sehir(don.originFull)} ({don.origin}) → {sehir(don.destinationFull)} ({don.destination})  {don.departureTime:%d.%m %H:%M}"
    )
    bloklar.append(blok)

print(f"\n{len(bloklar)} gezi bulundu:\n")
print("\n\n".join(bloklar))

if bloklar:
    mesaj = "\n\n".join(bloklar[:15])
    istek = urllib.request.Request(
        f"https://ntfy.sh/{NTFY_KONU}",
        data=mesaj.encode("utf-8"),
        headers={"Title": f"{len(bloklar)} ucuz gezi bulundu", "Tags": "airplane"},
    )
    urllib.request.urlopen(istek)
    print("\nTelefona gönderildi.")