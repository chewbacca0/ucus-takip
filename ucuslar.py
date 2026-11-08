import json
import os
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from collections import namedtuple
from datetime import date, timedelta
from pathlib import Path
from ryanair import Ryanair

# ================= AYARLAR =================
NTFY_KONU = os.environ.get("NTFY_KONU")

# Lublin'e yaklaşık 4-5 saat mesafedeki havalimanları
KALKIS_HAVALIMANLARI = ["LUZ", "WMI", "WAW", "RZE", "KRK", "KTW", "LCJ"]

# Her grup için: hangi ülkeler, dönüş gidişten kaç gün sonra olabilir
# "ulkeler": o ülkedeki tüm havalimanları
# "havalimanlari": sadece belirli havalimanları (ülkenin tamamı değil)
GRUPLAR = [
    {"ad": "Kisa (1-2 gun)",
     "ulkeler": ["Denmark", "Sweden", "Norway", "Austria", "Netherlands"],
     "havalimanlari": ["NCE"],  # Nice (Fransa'nın geri kalanı hariç)
     "donus_en_az": 0, "donus_en_cok": 1},
    {"ad": "Uzun (3-4 gun)",
     "ulkeler": ["Spain", "Portugal", "Germany", "Iceland", "Belgium"],
     "havalimanlari": [],
     "donus_en_az": 2, "donus_en_cok": 3},
]

# Hiçbir grupta istenmeyen havalimanları
HARIC_HAVALIMANLARI = ["FMM"]  # Memmingen
ONCELIKLI_ULKELER = ["Belgium"]  # Brugge/Gent için Charleroi

# ---- Saat kuralları ----
# Sabit "sabah git / akşam dön" yerine: orada geçirilen süre, ödenen
# gece sayısına göre yeterliyse gezi kabul edilir.
#   0 gece (günübirlik): en az 8 saat
#   1 gece: en az 28 saat   (örn. 07:00 git, ertesi gün 11:00 dön)
#   2 gece: en az 48 saat   (örn. 08:00 git, 2 gün sonra 08:00 dön)
#   3 gece: en az 68 saat
GIDIS_EN_GEC = "14:00"        # gidiş uçağı en geç bu saatte kalksın
MIN_SAAT_GECESIZ = 8
GECE_BASI_SAAT = 20

# Ryanair her sorguda sadece en ucuz kombinasyonu verdiği için iki ayrı
# saat aralığıyla soruyoruz: ideal (sabah git, akşam dön) ve esnek.
SAAT_ARALIKLARI = [
    {"git_en_gec": "10:00", "don_en_erken": "18:00"},   # ideal
    {"git_en_gec": GIDIS_EN_GEC, "don_en_erken": "00:00"},  # esnek
]

# Açık uçlu geziler: bir şehre git, yakındaki başka bir şehirden dön.
# Her çift iki yönde de aranır (Madrid'e git Sevilla'dan dön, ve tersi).
# Dönüş Lublin'e yakın 7 havalimanından herhangi birine olabilir.
# Bir şehrin birden fazla havalimanı varsa liste olarak yaz: ["CIA", "FCO"]
# Mantık: Polonya'dan uçakla 1. şehre in, otobüsle/trenle yakındaki
# 2. şehre geç (en fazla ~2,5 saat), orayı gezip uçakla Polonya'ya dön.
# Her çift iki yönde de aranır. Birden fazla havalimanı varsa liste yaz.
ACIK_UCLU_CIFTLER = [
    # --- Belçika / Hollanda ---
    (["CRL", "BRU"], "EIN"),       # Brüksel - Eindhoven, ~2 sa (arada Anvers)
    ("EIN", ["AMS", "RTM"]),       # Eindhoven - Amsterdam/Rotterdam, ~1,5 sa
    ("EIN", "MST"),                # Eindhoven - Maastricht, ~1 sa
    ("NRN", "EIN"),                # Düsseldorf Weeze - Eindhoven, ~1 sa
    # --- Avusturya / Slovakya ---
    ("VIE", "BTS"),                # Viyana - Bratislava, ~1 sa
    # --- İtalya ---
    (["CIA", "FCO"], "NAP"),       # Roma - Napoli, ~2,5 sa
    ("PSA", "BLQ"),                # Pisa - Bologna, ~2,5 sa (arada Floransa)
    (["TSF", "VCE"], "BLQ"),       # Venedik - Bologna, ~2 sa
    (["TSF", "VCE"], "VRN"),       # Venedik - Verona, ~1,5 sa
    ("BGY", "VRN"),                # Milano Bergamo - Verona, ~1,5 sa (arada Garda Gölü)
    ("BGY", "TRN"),                # Milano Bergamo - Torino, ~2 sa
    ("PSA", "GOA"),                # Pisa - Cenova, ~2 sa (arada Cinque Terre)
    ("BRI", "BDS"),                # Bari - Brindisi, ~1,5 sa (arada Polignano, Alberobello)
    ("TPS", "PMO"),                # Trapani - Palermo, ~1,5 sa
    (["TSF", "VCE"], "TRS"),       # Venedik - Trieste, ~2 sa
    # --- Slovenya ---
    ("TRS", "LJU"),                # Trieste - Ljubljana, ~1,5 sa
    # --- Almanya ---
    ("NRN", "CGN"),                # Düsseldorf Weeze - Köln, ~1,5 sa
    ("BRE", "HAM"),                # Bremen - Hamburg, ~1,5 sa
    ("NUE", "MUC"),                # Nürnberg - Münih, ~2 sa
    ("FKB", "SXB"),                # Baden-Baden - Strazburg, ~1 sa
    # --- Orta Avrupa ---
    ("BTS", "BUD"),                # Bratislava - Budapeşte, ~2,5 sa
    ("VIE", "BRQ"),                # Viyana - Brno, ~2 sa
    ("SZG", "MUC"),                # Salzburg - Münih, ~2 sa
    # --- İskandinavya ---
    ("CPH", "MMX"),                # Kopenhag - Malmö, ~1 sa
    # --- Hırvatistan ---
    ("SPU", "ZAD"),                # Split - Zadar, ~2 sa
]
ACIK_UCLU_DONUS_EN_AZ = 2   # gidişten en az kaç gün sonra dönüş
ACIK_UCLU_DONUS_EN_COK = 3  # gidişten en fazla kaç gün sonra dönüş

BASLANGIC = date(2026, 11, 1)
BITIS = date(2026, 12, 31)
MAX_FIYAT = 80       # gidiş-dönüş toplam, EUR
HER_YERDEN_MAX = 3   # her destinasyondan en fazla kaç seçenek

# ---- Google Flights (Wizz Air vb.) ----
# Google "her yere" araması yapmaz, varışları tek tek yazıyoruz.
# Ryanair'i yukarıdaki kısım zaten taradığı için Google'da hariç tutulur.
GOOGLE_ACIK = True
GOOGLE_GRUPLAR = [
    {"varislar": ["CPH", "BLL", "ARN", "GOT", "MMX", "OSL", "TRF", "BGO",
                  "VIE", "EIN", "AMS", "NCE"],
     "geceler": [1]},           # 1-2 günlük (ertesi gün dönüş)
    {"varislar": ["KEF", "CRL", "BRU",
                  "BCN", "MAD", "AGP", "ALC", "VLC", "SVQ",
                  "LIS", "OPO", "FAO",
                  "DTM", "CGN", "HAM", "BER", "MUC"],
     "geceler": [2, 3]},        # 3-4 günlük
]
GOOGLE_ONCELIKLI = ["CRL", "BRU"]

HAFIZA_DOSYASI = Path("bildirilenler.json")
# ===========================================


def yeterli_mi(git_zaman, don_zaman):
    """Orada geçen süre, gece sayısına göre yeterli mi?"""
    gece = (don_zaman.date() - git_zaman.date()).days
    saat = (don_zaman - git_zaman).total_seconds() / 3600
    return saat >= MIN_SAAT_GECESIZ + GECE_BASI_SAAT * gece


def sure_metni(git_zaman, don_zaman):
    gece = (don_zaman.date() - git_zaman.date()).days
    saat = round((don_zaman - git_zaman).total_seconds() / 3600)
    gece_yazi = "günübirlik" if gece == 0 else f"{gece} gece konaklama"
    return f"⏱ ~{saat} saat orada · {gece_yazi}"


def ulke(tam_ad):
    return tam_ad.split(", ")[-1]


def sehir(tam_ad):
    return tam_ad.split(", ")[0]


# ---------- 1. Tara ----------
api = Ryanair(currency="EUR")
bulunanlar = {}

gun = max(BASLANGIC, date.today() + timedelta(days=1))
while gun <= BITIS:
    print(f"Taraniyor: {gun}")
    for kod in KALKIS_HAVALIMANLARI:
        for grup in GRUPLAR:
          for aralik in SAAT_ARALIKLARI:
            try:
                geziler = api.get_cheapest_return_flights(
                    kod,
                    gun, gun,
                    gun + timedelta(days=grup["donus_en_az"]),
                    gun + timedelta(days=grup["donus_en_cok"]),
                    outbound_departure_time_from="00:00",
                    outbound_departure_time_to=aralik["git_en_gec"],
                    inbound_departure_time_from=aralik["don_en_erken"],
                    inbound_departure_time_to="23:59",
                    max_price=MAX_FIYAT,
                )
            except Exception as hata:
                print(f"  {kod} / {grup['ad']}: hata ({hata})")
                continue

            for g in geziler:
                if not yeterli_mi(g.outbound.departureTime, g.inbound.departureTime):
                    continue
                varis = g.outbound.destination
                if varis in HARIC_HAVALIMANLARI:
                    continue
                if (ulke(g.outbound.destinationFull) not in grup["ulkeler"]
                        and varis not in grup["havalimanlari"]):
                    continue
                if g.totalPrice > MAX_FIYAT:
                    continue
                anahtar = (g.outbound.flightNumber, g.outbound.departureTime,
                           g.inbound.flightNumber, g.inbound.departureTime)
                bulunanlar[anahtar] = g
            time.sleep(0.4)
    gun += timedelta(days=1)


# ---------- 1b. Açık uçlu geziler ----------
Gezi = namedtuple("Gezi", "totalPrice outbound inbound")

# Hangi havalimanına gidince hangisinden dönebiliriz
def liste(x):
    return [x] if isinstance(x, str) else list(x)


eslesme = {}
for a, b in ACIK_UCLU_CIFTLER:
    for x in liste(a):
        for y in liste(b):
            eslesme.setdefault(x, set()).add(y)
            eslesme.setdefault(y, set()).add(x)

donus_onbellek = {}  # (havalimani, tarih) -> o gün Polonya'ya dönüş uçuşları


def donusler(havalimani, tarih):
    anahtar = (havalimani, tarih)
    if anahtar not in donus_onbellek:
        try:
            ucuslar = api.get_cheapest_flights(
                havalimani, tarih, tarih,
                departure_time_from="00:00",
                departure_time_to="23:59",
                max_price=MAX_FIYAT,
            )
        except Exception as hata:
            print(f"  donus {havalimani} {tarih}: hata ({hata})")
            ucuslar = []
        donus_onbellek[anahtar] = [u for u in ucuslar
                                   if u.destination in KALKIS_HAVALIMANLARI]
        time.sleep(0.4)
    return donus_onbellek[anahtar]


if ACIK_UCLU_CIFTLER:
    gun = max(BASLANGIC, date.today() + timedelta(days=1))
    while gun <= BITIS:
        print(f"Acik uclu taraniyor: {gun}")
        for kod in KALKIS_HAVALIMANLARI:
            try:
                gidisler = api.get_cheapest_flights(
                    kod, gun, gun,
                    departure_time_from="00:00",
                    departure_time_to=GIDIS_EN_GEC,
                    max_price=MAX_FIYAT,
                )
            except Exception as hata:
                print(f"  {kod} gidis: hata ({hata})")
                gidisler = []
            time.sleep(0.4)

            for git in gidisler:
                for donus_yeri in eslesme.get(git.destination, []):
                    for ek in range(ACIK_UCLU_DONUS_EN_AZ, ACIK_UCLU_DONUS_EN_COK + 1):
                        for don in donusler(donus_yeri, gun + timedelta(days=ek)):
                            if not yeterli_mi(git.departureTime, don.departureTime):
                                continue
                            toplam = round(git.price + don.price, 2)
                            if toplam > MAX_FIYAT:
                                continue
                            anahtar = (git.flightNumber, git.departureTime,
                                       don.flightNumber, don.departureTime)
                            bulunanlar[anahtar] = Gezi(toplam, git, don)
        gun += timedelta(days=1)


# ---------- 2. Sırala, her yerden en fazla 3 tane al ----------
def sira(g):
    oncelikli = ulke(g.outbound.destinationFull) in ONCELIKLI_ULKELER
    return (not oncelikli, g.totalPrice)


sayac = {}
sonuclar = []
for g in sorted(bulunanlar.values(), key=sira):
    yer = (g.outbound.destination, g.inbound.origin)
    if sayac.get(yer, 0) < HER_YERDEN_MAX:
        sonuclar.append(g)
        sayac[yer] = sayac.get(yer, 0) + 1


# ---------- 3. Hafızayla karşılaştır ----------
if HAFIZA_DOSYASI.exists():
    hafiza = json.loads(HAFIZA_DOSYASI.read_text(encoding="utf-8"))
else:
    hafiza = {}


def gezi_anahtari(g):
    git_saat = g.outbound.departureTime.strftime("%Y-%m-%dT%H:%M")
    don_saat = g.inbound.departureTime.strftime("%Y-%m-%dT%H:%M")
    return f"{g.outbound.flightNumber}_{git_saat}_{g.inbound.flightNumber}_{don_saat}"


yeniler = []
for g in sonuclar:
    anahtar = gezi_anahtari(g)
    eski = hafiza.get(anahtar)
    if eski is None:
        yeniler.append((g, None))
    elif g.totalPrice < eski["fiyat"]:
        yeniler.append((g, eski["fiyat"]))
    hafiza[anahtar] = {
        "fiyat": g.totalPrice,
        "tarih": g.outbound.departureTime.strftime("%Y-%m-%d"),
    }



# ---------- 3b. Google Flights (Wizz Air vb.) ----------
def google_tara():
    from fli.models import (Airline, Airport, DateSearchFilters, FlightSegment,
                            MaxStops, PassengerInfo, SeatType,
                            TimeRestrictions, TripType)
    from fli.search import SearchDates

    gidis_saat = int(GIDIS_EN_GEC.split(":")[0])
    donus_saat = 0
    arayici = SearchDates()
    bas = max(BASLANGIC, date.today() + timedelta(days=1))
    bulunan = {}
    sayim = {"arama": 0, "hata": 0, "tarih": 0, "fiyat_uygun": 0}

    for grup in GOOGLE_GRUPLAR:
        for kalkis in KALKIS_HAVALIMANLARI:
            for varis in grup["varislar"]:
                for gece in grup["geceler"]:
                    bit = BITIS - timedelta(days=gece)
                    if bit <= bas:
                        continue
                    try:
                        filtre = DateSearchFilters(
                            trip_type=TripType.ROUND_TRIP,
                            passenger_info=PassengerInfo(adults=1),
                            flight_segments=[
                                FlightSegment(
                                    departure_airport=[[getattr(Airport, kalkis), 0]],
                                    arrival_airport=[[getattr(Airport, varis), 0]],
                                    travel_date=bas.isoformat(),
                                    time_restrictions=TimeRestrictions(
                                        earliest_departure=0,
                                        latest_departure=gidis_saat),
                                ),
                                FlightSegment(
                                    departure_airport=[[getattr(Airport, varis), 0]],
                                    arrival_airport=[[getattr(Airport, kalkis), 0]],
                                    travel_date=(bas + timedelta(days=gece)).isoformat(),
                                    time_restrictions=TimeRestrictions(
                                        earliest_departure=donus_saat,
                                        latest_departure=23),
                                ),
                            ],
                            stops=MaxStops.NON_STOP,
                            seat_type=SeatType.ECONOMY,
                            airlines_exclude=[Airline.FR],
                            from_date=bas.isoformat(),
                            to_date=bit.isoformat(),
                            duration=gece,
                        )
                        sayim["arama"] += 1
                        sonuc = arayici.search(filtre, currency="EUR") or []
                    except Exception as hata:
                        sayim["hata"] += 1
                        print(f"  Google {kalkis}-{varis}: hata ({type(hata).__name__}: {hata})")
                        time.sleep(2)
                        continue
                    sayim["tarih"] += len(sonuc)
                    for dp in sonuc:
                        if dp.price is None or dp.price > MAX_FIYAT:
                            continue
                        sayim["fiyat_uygun"] += 1
                        gidis = dp.date[0].date()
                        if len(dp.date) > 1:
                            donus = dp.date[1].date()
                        else:
                            donus = gidis + timedelta(days=gece)
                        anahtar = f"G_{kalkis}_{varis}_{gidis}_{donus}"
                        bulunan[anahtar] = {"kalkis": kalkis, "varis": varis,
                                            "gidis": gidis, "donus": donus,
                                            "fiyat": round(dp.price)}
                    print(f"Google {kalkis}-{varis} ({gece} gece): {len(sonuc)} tarih")
                    time.sleep(1)
    print(f"\nGOOGLE OZET: {sayim['arama']} arama, {sayim['hata']} hata, "
          f"{sayim['tarih']} tarih bulundu, {sayim['fiyat_uygun']} tanesi "
          f"{MAX_FIYAT} EUR altinda")
    return bulunan


def google_detay(g):
    """Bildirilecek bir gezi için havayolu adını ve uçuş saatlerini getirir."""
    try:
        from fli.models import (Airline, Airport, FlightSearchFilters,
                                FlightSegment, MaxStops, PassengerInfo,
                                SeatType, SortBy, TimeRestrictions, TripType)
        from fli.search import SearchFlights
        filtre = FlightSearchFilters(
            trip_type=TripType.ROUND_TRIP,
            passenger_info=PassengerInfo(adults=1),
            flight_segments=[
                FlightSegment(
                    departure_airport=[[getattr(Airport, g["kalkis"]), 0]],
                    arrival_airport=[[getattr(Airport, g["varis"]), 0]],
                    travel_date=g["gidis"].isoformat(),
                    time_restrictions=TimeRestrictions(
                        earliest_departure=0,
                        latest_departure=int(GIDIS_EN_GEC.split(":")[0])),
                ),
                FlightSegment(
                    departure_airport=[[getattr(Airport, g["varis"]), 0]],
                    arrival_airport=[[getattr(Airport, g["kalkis"]), 0]],
                    travel_date=g["donus"].isoformat(),
                    time_restrictions=TimeRestrictions(
                        earliest_departure=0,
                        latest_departure=23),
                ),
            ],
            stops=MaxStops.NON_STOP,
            seat_type=SeatType.ECONOMY,
            airlines_exclude=[Airline.FR],
            sort_by=SortBy.CHEAPEST,
        )
        sonuc = SearchFlights().search(filtre, top_n=1, currency="EUR")
        time.sleep(1)
        if not sonuc:
            return None
        git_u, don_u = sonuc[0][0], sonuc[0][-1]
        git_l, don_l = git_u.legs[0], don_u.legs[0]
        adlar = []
        for leg in (git_l, don_l):
            ad = leg.airline.value
            if ad not in adlar:
                adlar.append(ad)
        return " / ".join(adlar), git_l, don_l
    except Exception as hata:
        print(f"  Google detay {g['kalkis']}-{g['varis']}: hata ({hata})")
        return None


google_bloklar = []
g_reddedilen = 0
if GOOGLE_ACIK:
    print("\nGoogle Flights taraniyor...")
    try:
        g_bulunan = google_tara()
    except ImportError:
        print("flights kutuphanesi kurulu degil, Google atlandi.")
        g_bulunan = {}

    g_sayac = {}
    for anahtar, g in sorted(g_bulunan.items(),
                             key=lambda x: (x[1]["varis"] not in GOOGLE_ONCELIKLI,
                                            x[1]["fiyat"])):
        if g_sayac.get(g["varis"], 0) >= HER_YERDEN_MAX:
            continue
        g_sayac[g["varis"]] = g_sayac.get(g["varis"], 0) + 1

        eski = hafiza.get(anahtar)
        hafiza[anahtar] = {"fiyat": g["fiyat"], "tarih": g["gidis"].isoformat()}
        if eski is not None and g["fiyat"] >= eski["fiyat"]:
            continue

        yildiz = "⭐ " if g["varis"] in GOOGLE_ONCELIKLI else ""
        if eski is None:
            fiyat = f"{g['fiyat']} €"
        else:
            fiyat = f"{g['fiyat']} € (önce {eski['fiyat']} €) 📉"
        detay = google_detay(g)
        soru = (f"Flights from {g['kalkis']} to {g['varis']} "
                f"on {g['gidis']} through {g['donus']}")
        link = "https://www.google.com/travel/flights?q=" + urllib.parse.quote(soru)
        if detay and not yeterli_mi(detay[1].departure_datetime,
                                    detay[2].departure_datetime):
            g_reddedilen += 1
            continue  # saatler kötü, orada yeterince vakit yok
        if detay:
            havayolu, git_l, don_l = detay
            satirlar = (
                f"Gidiş: {git_l.departure_airport.name} → {git_l.arrival_airport.name}  "
                f"{git_l.departure_datetime:%d.%m %H:%M}\n"
                f"Dönüş: {don_l.departure_airport.name} → {don_l.arrival_airport.name}  "
                f"{don_l.departure_datetime:%d.%m %H:%M}\n"
                f"{sure_metni(git_l.departure_datetime, don_l.departure_datetime)}"
            )
        else:
            havayolu = "Wizz Air / diğer"
            satirlar = f"Gidiş {g['gidis']:%d.%m}, dönüş {g['donus']:%d.%m}"
        google_bloklar.append(
            f"🟪 {havayolu.upper()}\n"
            f"{yildiz}{g['kalkis']} ⇄ {g['varis']} - {fiyat}\n"
            f"{satirlar}\n"
            f"{link}"
        )
    print(f"Google: {len(google_bloklar)} yeni gezi bildirilecek, "
          f"{g_reddedilen} tanesi saat kuralina uymadigi icin elendi")

bugun = date.today().isoformat()
hafiza = {k: v for k, v in hafiza.items() if v["tarih"] >= bugun}
HAFIZA_DOSYASI.write_text(json.dumps(hafiza, indent=2), encoding="utf-8")


# ---------- 4. Bildirim ----------
bloklar = []
for g, eski_fiyat in yeniler:
    git = g.outbound
    don = g.inbound
    yildiz = "⭐ " if ulke(git.destinationFull) in ONCELIKLI_ULKELER else ""

    if eski_fiyat is None:
        fiyat = f"{g.totalPrice:.0f} €"
    else:
        fiyat = f"{g.totalPrice:.0f} € (önce {eski_fiyat:.0f} €) 📉"

    if git.destination == don.origin:
        yer_adi = sehir(git.destinationFull)
    else:
        yer_adi = f"🔀 {sehir(git.destinationFull)} → {sehir(don.originFull)}"
    baslik = f"{yildiz}{yer_adi} - {fiyat}"
    gidis = (f"Gidiş: {sehir(git.originFull)} ({git.origin}) → "
             f"{sehir(git.destinationFull)} ({git.destination})  "
             f"{git.departureTime:%d.%m %H:%M}")
    donus = (f"Dönüş: {sehir(don.originFull)} ({don.origin}) → "
             f"{sehir(don.destinationFull)} ({don.destination})  "
             f"{don.departureTime:%d.%m %H:%M}")
    sure = sure_metni(git.departureTime, don.departureTime)
    bloklar.append("🟦 RYANAIR\n" + baslik + "\n" + gidis + "\n" + donus + "\n" + sure)

bloklar = bloklar + google_bloklar

print("")
print(f"Ryanair: {len(sonuclar)} gezi. Bildirilecek yeni/ucuzlamis: {len(bloklar)}")
print("")
print("\n\n".join(bloklar))

if bloklar and NTFY_KONU:
    mesaj = "\n\n".join(bloklar[:15])
    istek = urllib.request.Request(
        f"https://ntfy.sh/{NTFY_KONU}",
        data=mesaj.encode("utf-8"),
        headers={"Title": f"{len(bloklar)} yeni ucuz gezi", "Tags": "airplane"},
    )
    urllib.request.urlopen(istek)
    print("Telefona gonderildi.")
elif not bloklar:
    print("Yeni bir sey yok, bildirim gonderilmedi.")
