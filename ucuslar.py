"""Ucuz uçuş takip botu.

Üç bölüm halinde bildirim gönderir:
  1. RYANAIR      : gidiş-dönüş, tüm filtrelere uyan geziler
  2. GOOGLE       : Wizz Air ve diğer havayolları (saatler esnek, uymayanlar ⚠️)
  3. KÜÇÜK ŞEHİR  : bir şehre in, yakındaki başka şehirden dön (tüm havayolları)
"""
import json
import os
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

from ryanair import Ryanair

# ======================= AYARLAR =======================
NTFY_KONU = os.environ.get("NTFY_KONU")

# Lublin'e yaklaşık 4-5 saat mesafedeki havalimanları
KALKIS_HAVALIMANLARI = ["LUZ", "WMI", "WAW", "RZE", "KRK", "KTW", "LCJ"]

BASLANGIC = date(2026, 11, 1)
BITIS = date(2026, 12, 31)
ONCELIKLI_AY = 11            # bu aydaki geziler her bölümde en üstte

GIDIS_EN_GEC = "14:00"       # gidiş uçağı en geç bu saatte kalksın
DONUS_EN_ERKEN = "17:00"     # dönüş uçağı en erken bu saatte kalksın
MAX_FIYAT = 80               # gidiş-dönüş toplam, EUR
HER_YERDEN_MAX = 3           # her yerden en fazla kaç seçenek

# ---- 1. Ryanair gidiş-dönüş ----
# "ulkeler": o ülkedeki tüm havalimanları, "havalimanlari": sadece bunlar
# "donus_en_az/en_cok": dönüş gidişten kaç gün sonra (0 = aynı gün)
GRUPLAR = [
    {"ad": "Kisa (1-2 gun)",
     "ulkeler": ["Denmark", "Sweden", "Norway", "Austria", "Netherlands"],
     "havalimanlari": ["NCE"],
     "donus_en_az": 0, "donus_en_cok": 1},
    {"ad": "Uzun (3-4 gun)",
     "ulkeler": ["Spain", "Portugal", "Germany", "Iceland", "Belgium"],
     "havalimanlari": [],
     "donus_en_az": 2, "donus_en_cok": 3},
]
HARIC_HAVALIMANLARI = ["FMM"]      # gidiş-dönüşte istenmeyenler (Memmingen)
ONCELIKLI_ULKELER = ["Belgium"]    # Brugge/Gent için Charleroi

# ---- 2. Google Flights (Wizz Air vb., Ryanair hariç) ----
GOOGLE_ACIK = True
GOOGLE_GRUPLAR = [
    {"varislar": ["CPH", "BLL", "ARN", "GOT", "MMX", "OSL", "TRF", "BGO",
                  "VIE", "EIN", "AMS", "NCE"],
     "geceler": [1]},
    {"varislar": ["KEF", "CRL", "BRU",
                  "BCN", "MAD", "AGP", "ALC", "VLC", "SVQ",
                  "LIS", "OPO", "FAO",
                  "DTM", "CGN", "HAM", "BER", "MUC"],
     "geceler": [2, 3]},
]
GOOGLE_ONCELIKLI = ["CRL", "BRU"]

# ---- 3. Küçük şehir rotaları (açık uçlu) ----
# Bir şehre in, otobüs/trenle yakındaki şehre geç, oradan Polonya'ya dön.
# Her rota iki yönde de aranır. Birden fazla havalimanı varsa liste yaz.
KUCUK_SEHIR_MAX_FIYAT = 85   # iki tek yön biletin toplamı, EUR
KUCUK_SEHIR_DONUS_EN_AZ = 2  # 3-4 günlük gezi: dönüş 2-3 gün sonra
KUCUK_SEHIR_DONUS_EN_COK = 3
KUCUK_SEHIR_ROTALARI = [
    # --- Almanya ---
    ("FMM", "MUC", "~1,5 sa · arada Neuschwanstein, Füssen"),
    ("FMM", "STR", "~2 sa · arada Ulm"),
    ("FMM", "SZG", "~3 sa · Alpler üzerinden"),
    ("NRN", "CGN", "~1,5 sa"),
    ("NRN", "DUS", "~1 sa"),
    ("NRN", "DTM", "~1,5 sa"),
    ("HHN", "FRA", "~1,5 sa · Ren vadisi"),
    ("HHN", "CGN", "~2 sa"),
    ("BRE", "HAM", "~1,5 sa"),
    ("NUE", "MUC", "~1,5 sa"),
    ("FKB", "STR", "~1 sa · arada Kara Orman"),
    ("FKB", "SXB", "~1 sa"),
    ("LEJ", "BER", "~1,5 sa"),
    ("LEJ", "DRS", "~1 sa"),
    ("DTM", "CGN", "~1 sa"),
    # --- Hollanda / Belçika / Lüksemburg ---
    ("NRN", "EIN", "~1 sa · arada Nijmegen"),
    ("NRN", "AMS", "~2 sa"),
    ("EIN", ["CRL", "BRU"], "~2 sa · arada Anvers, Gent"),
    ("EIN", ["AMS", "RTM"], "~1,5 sa · arada Utrecht, Delft, Lahey"),
    ("MST", ["CRL", "BRU"], "~1,5 sa · arada Liège"),
    ("MST", "CGN", "~1,5 sa · arada Aachen"),
    ("CRL", "BRU", "~1 sa · arada Gent, Brugge"),
    ("CRL", "LUX", "~2,5 sa"),
    # --- İtalya ---
    ("BGY", "VRN", "~1,5 sa · arada Garda Gölü"),
    ("BGY", ["VCE", "TSF"], "~3 sa · arada Verona"),
    ("BGY", "TRN", "~2 sa"),
    ("BGY", "MXP", "~1 sa · arada Como Gölü"),
    (["TSF", "VCE"], "BLQ", "~2 sa · arada Padova"),
    (["TSF", "VCE"], "TRS", "~2 sa"),
    ("TRS", "LJU", "~1,5 sa"),
    ("PSA", "BLQ", "~2,5 sa · arada Floransa"),
    ("PSA", "GOA", "~2 sa · arada Cinque Terre"),
    ("PSA", ["CIA", "FCO"], "~3 sa · arada Siena"),
    ("BLQ", "AOI", "~2 sa · Adriyatik sahili"),
    ("PSR", ["CIA", "FCO"], "~2,5 sa"),
    (["CIA", "FCO"], "NAP", "~2,5 sa · arada Pompeii"),
    ("NAP", "BRI", "~3 sa · arada Matera"),
    ("BRI", "BDS", "~1,5 sa · arada Polignano, Alberobello"),
    ("TPS", "PMO", "~1,5 sa"),
    ("CTA", "PMO", "~2,5 sa"),
    # --- Fransa ---
    ("BVA", "LIL", "~2 sa · Paris üzerinden"),
    ("BVA", "CRL", "~3,5 sa · Paris/Lille üzerinden"),
    ("NCE", "MRS", "~2,5 sa · arada Cannes"),
    ("NCE", "GOA", "~3 sa · arada Monako, Sanremo"),
    ("LYS", "GVA", "~2 sa"),
    ("LYS", "GNB", "~1 sa"),
    ("MRS", "MPL", "~2 sa · arada Arles, Nîmes"),
    ("TLS", "CCF", "~1 sa"),
    ("CCF", "MPL", "~1,5 sa"),
    ("CCF", "GRO", "~3 sa"),
    ("BOD", "BIQ", "~2 sa · Biarritz"),
    # --- İspanya ---
    ("GRO", "BCN", "~1,5 sa · arada Figueres, Costa Brava"),
    ("REU", "BCN", "~1,5 sa · arada Tarragona"),
    ("ZAZ", "BCN", "~1,5 sa"),
    ("BCN", "VLC", "~3 sa"),
    ("MAD", "VLC", "~2 sa"),
    ("MAD", "SVQ", "~2,5 sa · arada Córdoba"),
    ("VLC", "ALC", "~2 sa"),
    ("ALC", "RMU", "~1 sa"),
    ("SVQ", "AGP", "~2,5 sa"),
    ("AGP", "GRX", "~1,5 sa · Elhamra"),
    ("SDR", "BIO", "~1 sa"),
    ("BIO", "EAS", "~1 sa · San Sebastián"),
    # --- Bonus ---
    ("OPO", "LIS", "~3 sa · arada Coimbra"),
    ("FAO", "SVQ", "~2,5 sa"),
    ("VIE", "BTS", "~1 sa"),
    ("VIE", "BRQ", "~2 sa"),
    ("BTS", "BUD", "~2,5 sa"),
    ("SZG", "MUC", "~2 sa"),
    ("CPH", "MMX", "~1 sa"),
    ("SPU", "ZAD", "~2 sa"),
]

# Bildirimde gösterilecek kısa şehir adları
SEHIR = {
    "LUZ": "Lublin", "WMI": "Varşova Modlin", "WAW": "Varşova", "RZE": "Rzeszów",
    "KRK": "Kraków", "KTW": "Katowice", "LCJ": "Łódź",
    "FMM": "Memmingen", "MUC": "Münih", "STR": "Stuttgart", "SZG": "Salzburg",
    "NRN": "Weeze", "CGN": "Köln", "DUS": "Düsseldorf", "DTM": "Dortmund",
    "HHN": "Frankfurt-Hahn", "FRA": "Frankfurt", "BRE": "Bremen", "HAM": "Hamburg",
    "NUE": "Nürnberg", "FKB": "Baden-Baden", "SXB": "Strazburg", "LEJ": "Leipzig",
    "BER": "Berlin", "DRS": "Dresden", "EIN": "Eindhoven", "AMS": "Amsterdam",
    "RTM": "Rotterdam", "MST": "Maastricht", "CRL": "Brüksel Charleroi",
    "BRU": "Brüksel", "LUX": "Lüksemburg", "BGY": "Bergamo", "VRN": "Verona",
    "VCE": "Venedik", "TSF": "Venedik Treviso", "TRN": "Torino",
    "MXP": "Milano Malpensa", "BLQ": "Bologna", "TRS": "Trieste",
    "LJU": "Ljubljana", "PSA": "Pisa", "GOA": "Cenova", "CIA": "Roma Ciampino",
    "FCO": "Roma", "AOI": "Ancona", "PSR": "Pescara", "NAP": "Napoli",
    "BRI": "Bari", "BDS": "Brindisi", "TPS": "Trapani", "PMO": "Palermo",
    "CTA": "Katanya", "BVA": "Paris Beauvais", "LIL": "Lille", "NCE": "Nice",
    "MRS": "Marsilya", "LYS": "Lyon", "GVA": "Cenevre", "GNB": "Grenoble",
    "MPL": "Montpellier", "TLS": "Toulouse", "CCF": "Carcassonne",
    "BOD": "Bordeaux", "BIQ": "Biarritz", "GRO": "Girona", "BCN": "Barselona",
    "REU": "Reus", "ZAZ": "Zaragoza", "VLC": "Valensiya", "MAD": "Madrid",
    "SVQ": "Sevilla", "ALC": "Alicante", "RMU": "Murcia", "AGP": "Malaga",
    "GRX": "Granada", "SDR": "Santander", "BIO": "Bilbao", "EAS": "San Sebastián",
    "OPO": "Porto", "LIS": "Lizbon", "FAO": "Faro", "VIE": "Viyana",
    "BTS": "Bratislava", "BRQ": "Brno", "BUD": "Budapeşte", "CPH": "Kopenhag",
    "MMX": "Malmö", "SPU": "Split", "ZAD": "Zadar", "KEF": "Reykjavík",
    "BLL": "Billund", "ARN": "Stockholm", "GOT": "Göteborg", "OSL": "Oslo",
    "TRF": "Oslo Torp", "BGO": "Bergen",
}

HAFIZA_DOSYASI = Path("bildirilenler.json")
MAX_MESAJ_BAYT = 3800        # ntfy 4096 baytın üstünü dosya olarak gönderir
BOLUM_MAX = 12               # her bölümden en fazla kaç gezi bildirilsin
# Fazlası bildirim olarak bölünür: her bölüm ayrı bildirim, sığmazsa (1/2), (2/2)...
# BOLUM_MAX'ı geçen geziler bildirilmez ve sonradan da "yeni" diye gelmez.
# =======================================================


def ad(kod):
    return SEHIR.get(kod, kod)


def liste(x):
    return [x] if isinstance(x, str) else list(x)


def saat_int(metin):
    return int(metin.split(":")[0])


def ulke(tam_ad):
    return tam_ad.split(", ")[-1]


def kisa(tam_ad):
    return tam_ad.split(", ")[0]


def nm(kod, tam_ad):
    """Türkçe kısa ad varsa onu, yoksa Ryanair'in verdiği adı kullan."""
    return SEHIR.get(kod, kisa(tam_ad))


def bas_tarihi():
    return max(BASLANGIC, date.today() + timedelta(days=1))


def gunler():
    gun = bas_tarihi()
    while gun <= BITIS:
        yield gun
        gun += timedelta(days=1)


def ucus(havayolu, kalkis, kalkis_ad, varis, varis_ad, zaman, saat_yok=False):
    return {"havayolu": havayolu, "kalkis": kalkis, "kalkis_ad": kalkis_ad,
            "varis": varis, "varis_ad": varis_ad, "zaman": zaman,
            "saat_yok": saat_yok}


def saat_uyarilari(gidis, donus):
    """Google bölümleri için: saat kuralına uymayanları işaretle."""
    u = {}
    if not gidis.get("saat_yok") and gidis["zaman"].strftime("%H:%M") > GIDIS_EN_GEC:
        u["gidis"] = "⚠️ geç gidiş"
    if not donus.get("saat_yok") and donus["zaman"].strftime("%H:%M") < DONUS_EN_ERKEN:
        u["donus"] = "⚠️ erken dönüş"
    return u


def sirala(geziler, oncelikli=lambda g: False):
    return sorted(geziler, key=lambda g: (g["tarih"].month != ONCELIKLI_AY,
                                          not oncelikli(g), g["fiyat"]))


def her_yerden_sinirla(geziler, yer):
    sayac, sonuc = {}, []
    for g in geziler:
        k = yer(g)
        if sayac.get(k, 0) < HER_YERDEN_MAX:
            sonuc.append(g)
            sayac[k] = sayac.get(k, 0) + 1
    return sonuc


# ============ 1. RYANAIR GİDİŞ-DÖNÜŞ ============
api = Ryanair(currency="EUR")


def ryanair_gidis_donus():
    bulunan = {}
    for gun in gunler():
        print(f"Ryanair taraniyor: {gun}")
        for kod in KALKIS_HAVALIMANLARI:
            for grup in GRUPLAR:
                try:
                    geziler = api.get_cheapest_return_flights(
                        kod, gun, gun,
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
                for t in geziler:
                    git, don = t.outbound, t.inbound
                    if git.destination in HARIC_HAVALIMANLARI:
                        continue
                    if (ulke(git.destinationFull) not in grup["ulkeler"]
                            and git.destination not in grup["havalimanlari"]):
                        continue
                    if t.totalPrice > MAX_FIYAT:
                        continue
                    anahtar = (f"R_{git.origin}_{git.destination}_"
                               f"{git.departureTime:%Y-%m-%dT%H:%M}_"
                               f"{don.departureTime:%Y-%m-%dT%H:%M}")
                    bulunan[anahtar] = {
                        "anahtar": anahtar, "bolum": "ryanair",
                        "fiyat": round(t.totalPrice), "tarih": git.departureTime.date(),
                        "baslik": nm(git.destination, git.destinationFull),
                        "oncelikli": ulke(git.destinationFull) in ONCELIKLI_ULKELER,
                        "yer": git.destination,
                        "gidis": ucus("Ryanair", git.origin, nm(git.origin, git.originFull),
                                      git.destination, nm(git.destination, git.destinationFull),
                                      git.departureTime),
                        "donus": ucus("Ryanair", don.origin, nm(don.origin, don.originFull),
                                      don.destination, nm(don.destination, don.destinationFull),
                                      don.departureTime),
                    }
                time.sleep(0.4)
    geziler = sirala(bulunan.values(), lambda g: g["oncelikli"])
    return her_yerden_sinirla(geziler, lambda g: g["yer"])


# ============ 3a. KÜÇÜK ŞEHİR — RYANAIR ============
def eslesme_tablosu():
    """Hangi havalimanına inince hangisinden dönülebilir + rota notu."""
    tablo = {}
    for a, b, notu in KUCUK_SEHIR_ROTALARI:
        for x in liste(a):
            for y in liste(b):
                tablo.setdefault(x, {})[y] = notu
                tablo.setdefault(y, {})[x] = notu
    return tablo


ESLESME = eslesme_tablosu()


def kucuk_anahtar(gidis_varis, donus_kalkis, gidis_tarih, donus_tarih):
    return f"K_{gidis_varis}_{donus_kalkis}_{gidis_tarih}_{donus_tarih}"


def kucuk_gezi(anahtar, fiyat, gidis, donus):
    return {
        "anahtar": anahtar, "bolum": "kucuk", "fiyat": round(fiyat),
        "tarih": gidis["zaman"].date(),
        "baslik": f"🔀 {ad(gidis['varis'])} → {ad(donus['kalkis'])}",
        "yer": (gidis["varis"], donus["kalkis"]),
        "not": f"🚌 {ad(gidis['varis'])} ↔ {ad(donus['kalkis'])} "
               f"{ESLESME[gidis['varis']][donus['kalkis']]}",
        "gidis": gidis, "donus": donus,
    }


def ryanair_kucuk_sehir():
    onbellek = {}

    def donusler(havalimani, tarih):
        k = (havalimani, tarih)
        if k not in onbellek:
            try:
                ucuslar = api.get_cheapest_flights(
                    havalimani, tarih, tarih,
                    departure_time_from=DONUS_EN_ERKEN, departure_time_to="23:59",
                    max_price=KUCUK_SEHIR_MAX_FIYAT)
            except Exception as hata:
                print(f"  donus {havalimani} {tarih}: hata ({hata})")
                ucuslar = []
            onbellek[k] = [u for u in ucuslar if u.destination in KALKIS_HAVALIMANLARI]
            time.sleep(0.4)
        return onbellek[k]

    bulunan = {}
    for gun in gunler():
        print(f"Kucuk sehir (Ryanair) taraniyor: {gun}")
        for kod in KALKIS_HAVALIMANLARI:
            try:
                gidisler = api.get_cheapest_flights(
                    kod, gun, gun,
                    departure_time_from="00:00", departure_time_to=GIDIS_EN_GEC,
                    max_price=KUCUK_SEHIR_MAX_FIYAT)
            except Exception as hata:
                print(f"  {kod} gidis: hata ({hata})")
                gidisler = []
            time.sleep(0.4)
            for git in gidisler:
                for donus_yeri in ESLESME.get(git.destination, {}):
                    for ek in range(KUCUK_SEHIR_DONUS_EN_AZ, KUCUK_SEHIR_DONUS_EN_COK + 1):
                        for don in donusler(donus_yeri, gun + timedelta(days=ek)):
                            toplam = git.price + don.price
                            if toplam > KUCUK_SEHIR_MAX_FIYAT:
                                continue
                            anahtar = kucuk_anahtar(git.destination, don.origin,
                                                    git.departureTime.date(),
                                                    don.departureTime.date())
                            eski = bulunan.get(anahtar)
                            if eski and eski["fiyat"] <= toplam:
                                continue
                            bulunan[anahtar] = kucuk_gezi(
                                anahtar, toplam,
                                ucus("Ryanair", git.origin, nm(git.origin, git.originFull),
                                     git.destination, nm(git.destination, git.destinationFull),
                                     git.departureTime),
                                ucus("Ryanair", don.origin, nm(don.origin, don.originFull),
                                     don.destination, nm(don.destination, don.destinationFull),
                                     don.departureTime))
    return bulunan


# ============ 2 + 3b. GOOGLE FLIGHTS ============
G_SAYIM = {"arama": 0, "hata": 0, "tarih": 0}


def google_modulleri():
    from fli import models, search
    return models, search


def g_segment(models, kalkislar, varislar, tarih):
    return models.FlightSegment(
        departure_airport=[[getattr(models.Airport, k), 0] for k in kalkislar],
        arrival_airport=[[getattr(models.Airport, v), 0] for v in varislar],
        travel_date=tarih.isoformat(),
    )


def google_takvim(models, search, segmentler, gece, ryanair_haric):
    """Tarih takvimi: her tarih için en ucuz fiyat. {(gidis, donus): fiyat}"""
    bas = bas_tarihi()
    bit = BITIS - timedelta(days=gece or 0)
    if bit < bas:
        return {}
    filtre = models.DateSearchFilters(
        trip_type=models.TripType.ROUND_TRIP if gece else models.TripType.ONE_WAY,
        passenger_info=models.PassengerInfo(adults=1),
        flight_segments=segmentler,
        stops=models.MaxStops.NON_STOP,
        seat_type=models.SeatType.ECONOMY,
        airlines_exclude=[models.Airline.FR] if ryanair_haric else None,
        from_date=bas.isoformat(), to_date=bit.isoformat(),
        duration=gece,
    )
    G_SAYIM["arama"] += 1
    try:
        sonuc = search.SearchDates().search(filtre, currency="EUR") or []
    except Exception as hata:
        G_SAYIM["hata"] += 1
        print(f"  Google hata ({type(hata).__name__}: {hata})")
        return {}
    finally:
        time.sleep(1)
    G_SAYIM["tarih"] += len(sonuc)
    cikti = {}
    for dp in sonuc:
        if dp.price is None:
            continue
        gidis = dp.date[0].date()
        donus = dp.date[1].date() if len(dp.date) > 1 else None
        cikti[(gidis, donus)] = dp.price
    return cikti


def google_detay(models, search, segmentler, ryanair_haric):
    """Belirli tarihler için en ucuz uçuşun havayolu ve saatleri."""
    try:
        filtre = models.FlightSearchFilters(
            trip_type=(models.TripType.ROUND_TRIP if len(segmentler) == 2
                       else models.TripType.ONE_WAY),
            passenger_info=models.PassengerInfo(adults=1),
            flight_segments=segmentler,
            stops=models.MaxStops.NON_STOP,
            seat_type=models.SeatType.ECONOMY,
            airlines_exclude=[models.Airline.FR] if ryanair_haric else None,
            sort_by=models.SortBy.CHEAPEST,
        )
        sonuc = search.SearchFlights().search(filtre, top_n=1, currency="EUR")
        time.sleep(1)
        if not sonuc:
            print("  Google detay: sonuc bos")
            return None
        ilk = sonuc[0]
        parcalar = list(ilk) if isinstance(ilk, tuple) else [ilk]
        cikti = []
        for p in parcalar:
            leg = p.legs[0]
            k, v = leg.departure_airport.name.lstrip("_"), leg.arrival_airport.name.lstrip("_")
            cikti.append(ucus(leg.airline.value, k, ad(k), v, ad(v), leg.departure_datetime))
        return cikti
    except Exception as hata:
        print(f"  Google detay hata ({type(hata).__name__}: {hata})")
        return None


def google_linki(kalkis, varis, gidis, donus=None):
    soru = f"Flights from {kalkis} to {varis} on {gidis}"
    if donus:
        soru += f" through {donus}"
    return "https://www.google.com/travel/flights?q=" + urllib.parse.quote(soru)


def google_gidis_donus(models, search):
    """Aday listesi (detaysız). Detay sadece bildirilecekler için alınır."""
    adaylar = []
    for grup in GOOGLE_GRUPLAR:
        for varis in grup["varislar"]:
            for gece in grup["geceler"]:
                bas = bas_tarihi()
                takvim = google_takvim(models, search, [
                    g_segment(models, KALKIS_HAVALIMANLARI, [varis], bas),
                    g_segment(models, [varis], KALKIS_HAVALIMANLARI, bas + timedelta(days=gece)),
                ], gece, ryanair_haric=True)
                print(f"Google {varis} ({gece} gece): {len(takvim)} tarih")
                for (gidis, donus), fiyat in takvim.items():
                    if fiyat > MAX_FIYAT:
                        continue
                    donus = donus or gidis + timedelta(days=gece)
                    adaylar.append({
                        "anahtar": f"G_{varis}_{gidis}_{donus}", "bolum": "google",
                        "fiyat": round(fiyat), "tarih": gidis,
                        "baslik": f"{ad(varis)} ({varis})", "yer": varis,
                        "oncelikli": varis in GOOGLE_ONCELIKLI,
                        "_varis": varis, "_gidis": gidis, "_donus": donus,
                    })
    adaylar = sirala(adaylar, lambda g: g["oncelikli"])
    return her_yerden_sinirla(adaylar, lambda g: g["yer"])


def google_gidis_donus_detay(models, search, g):
    detay = google_detay(models, search, [
        g_segment(models, KALKIS_HAVALIMANLARI, [g["_varis"]], g["_gidis"]),
        g_segment(models, [g["_varis"]], KALKIS_HAVALIMANLARI, g["_donus"]),
    ], ryanair_haric=True)
    if detay and len(detay) >= 2:
        g["gidis"], g["donus"] = detay[0], detay[-1]
        g["uyari"] = saat_uyarilari(g["gidis"], g["donus"])
        g["link"] = google_linki(g["gidis"]["kalkis"], g["_varis"], g["_gidis"], g["_donus"])
    else:
        g["gidis"] = g["donus"] = None
        g["link"] = google_linki("Poland", g["_varis"], g["_gidis"], g["_donus"])
    return g


def google_kucuk_sehir(models, search, ryanair_bulunan):
    """Tek yön takvimlerini birleştirerek açık uçlu adaylar üretir."""
    havalimanlari = sorted(ESLESME)
    gidis_fiyat, donus_fiyat = {}, {}
    bas = bas_tarihi()
    for h in havalimanlari:
        t = google_takvim(models, search,
                          [g_segment(models, KALKIS_HAVALIMANLARI, [h], bas)],
                          None, ryanair_haric=False)
        gidis_fiyat[h] = {g: f for (g, _), f in t.items()}
        t = google_takvim(models, search,
                          [g_segment(models, [h], KALKIS_HAVALIMANLARI, bas)],
                          None, ryanair_haric=False)
        donus_fiyat[h] = {g: f for (g, _), f in t.items()}
        print(f"Google kucuk sehir {h}: {len(gidis_fiyat[h])} gidis, "
              f"{len(donus_fiyat[h])} donus tarihi")

    adaylar = []
    for a, donulecekler in ESLESME.items():
        for gidis, f1 in gidis_fiyat.get(a, {}).items():
            for b in donulecekler:
                for ek in range(KUCUK_SEHIR_DONUS_EN_AZ, KUCUK_SEHIR_DONUS_EN_COK + 1):
                    donus = gidis + timedelta(days=ek)
                    f2 = donus_fiyat.get(b, {}).get(donus)
                    if f2 is None or f1 + f2 > KUCUK_SEHIR_MAX_FIYAT:
                        continue
                    anahtar = kucuk_anahtar(a, b, gidis, donus)
                    if anahtar in ryanair_bulunan:
                        continue  # Ryanair'de zaten var (saatleri uygun)
                    adaylar.append({"anahtar": anahtar, "fiyat": round(f1 + f2),
                                    "tarih": gidis, "yer": (a, b),
                                    "_a": a, "_b": b, "_gidis": gidis, "_donus": donus})
    adaylar = sirala(adaylar)
    return her_yerden_sinirla(adaylar, lambda g: g["yer"])


def google_kucuk_sehir_detay(models, search, g):
    gidis = google_detay(models, search, [
        g_segment(models, KALKIS_HAVALIMANLARI, [g["_a"]], g["_gidis"])], False)
    donus = google_detay(models, search, [
        g_segment(models, [g["_b"]], KALKIS_HAVALIMANLARI, g["_donus"])], False)
    gece_yarisi = datetime.min.time()
    gidis = gidis[0] if gidis else ucus(
        "havayolu ?", "PL", "Polonya", g["_a"], ad(g["_a"]),
        datetime.combine(g["_gidis"], gece_yarisi), saat_yok=True)
    donus = donus[0] if donus else ucus(
        "havayolu ?", g["_b"], ad(g["_b"]), "PL", "Polonya",
        datetime.combine(g["_donus"], gece_yarisi), saat_yok=True)
    yeni = kucuk_gezi(g["anahtar"], g["fiyat"], gidis, donus)
    yeni["tarih"] = g["tarih"]
    yeni["uyari"] = saat_uyarilari(gidis, donus)
    yeni["link"] = google_linki(gidis["kalkis"] if gidis["kalkis"] != "PL" else "Poland",
                                g["_a"], g["_gidis"])
    return yeni


# ============ HAFIZA ============
if HAFIZA_DOSYASI.exists():
    hafiza = json.loads(HAFIZA_DOSYASI.read_text(encoding="utf-8"))
else:
    hafiza = {}


def yeni_mi(g):
    """Yeni ya da ucuzlamışsa eski fiyatı (ya da 0) döner, değilse None."""
    eski = hafiza.get(g["anahtar"])
    if eski is None:
        return 0
    if g["fiyat"] < eski["fiyat"]:
        return eski["fiyat"]
    return None


def hafizaya_yaz(g):
    hafiza[g["anahtar"]] = {"fiyat": g["fiyat"], "tarih": g["tarih"].isoformat()}


# ============ BİLDİRİM METNİ ============
def zaman_metni(f):
    if f.get("saat_yok"):
        return f"{f['zaman']:%d.%m} (saat için linke bak)"
    return f"{f['zaman']:%d.%m %H:%M}"


def blok(g):
    fiyat = f"{g['fiyat']} €"
    if g.get("eski_fiyat"):
        fiyat += f" (önce {g['eski_fiyat']} €) 📉"
    yildiz = "⭐ " if g.get("oncelikli") else ""
    u = g.get("uyari", {})
    satirlar = []

    if g["bolum"] == "ryanair":
        satirlar.append("🟦 RYANAIR")
    elif g["bolum"] == "google":
        satirlar.append("🟪 " + (g["gidis"]["havayolu"].upper() if g["gidis"]
                                else "WIZZ AIR / DİĞER"))
    satirlar.append(f"{yildiz}{g['baslik']} - {fiyat}")

    if g["gidis"]:
        for etiket, f, uyari in (("Gidiş", g["gidis"], u.get("gidis")),
                                 ("Dönüş", g["donus"], u.get("donus"))):
            satir = (f"{etiket}: {f['kalkis_ad']} ({f['kalkis']}) → "
                     f"{f['varis_ad']} ({f['varis']})  {zaman_metni(f)}")
            if g["bolum"] == "kucuk":
                satir += f"  [{f['havayolu']}]"
            if uyari:
                satir += f" {uyari}"
            satirlar.append(satir)
    else:
        satirlar.append(f"Gidiş {g['_gidis']:%d.%m}, dönüş {g['_donus']:%d.%m}")

    if g.get("not"):
        satirlar.append(g["not"])
    if g.get("link"):
        satirlar.append(g["link"])
    return "\n".join(satirlar)


# ============ ÇALIŞTIR ============
bolumler = {"ryanair": [], "google": [], "kucuk": []}
atlanan = []   # BOLUM_MAX'ı aşanlar: bildirilmez ama hafızaya yazılır


def ayir(adaylar):
    """Yeni/ucuzlamış olanlardan ilk BOLUM_MAX'ı döner, kalanı atlanana ekler."""
    yeniler = []
    for g in adaylar:
        eski = yeni_mi(g)
        if eski is None:
            continue
        g["eski_fiyat"] = eski
        yeniler.append(g)
    atlanan.extend(yeniler[BOLUM_MAX:])
    return yeniler[:BOLUM_MAX]


# 1. Ryanair gidiş-dönüş
bolumler["ryanair"] = ayir(ryanair_gidis_donus())

# 3a. Küçük şehir — Ryanair adayları
r_kucuk = ryanair_kucuk_sehir()
kucuk_adaylar = list(r_kucuk.values())

# 2 + 3b. Google
models = None
if GOOGLE_ACIK:
    try:
        models, search = google_modulleri()
    except ImportError:
        print("flights kutuphanesi kurulu degil, Google atlandi.")
    if models:
        print("\nGoogle Flights taraniyor...")
        # Detay (havayolu, saat) sadece bildirilecek ilk BOLUM_MAX için alınır
        for g in ayir(google_gidis_donus(models, search)):
            try:
                bolumler["google"].append(google_gidis_donus_detay(models, search, g))
            except Exception as hata:
                print(f"  Google detay hata ({type(hata).__name__}: {hata})")
        kucuk_adaylar += google_kucuk_sehir(models, search, r_kucuk)
        print(f"\nGOOGLE OZET: {G_SAYIM['arama']} arama, {G_SAYIM['hata']} hata, "
              f"{G_SAYIM['tarih']} tarih bulundu")

# 3. Küçük şehir: Ryanair + Google adaylarını birlikte sırala, ilk BOLUM_MAX
kucuk_adaylar = her_yerden_sinirla(sirala(kucuk_adaylar), lambda g: g["yer"])
for g in ayir(kucuk_adaylar):
    if "bolum" not in g:   # Google adayı: detayını şimdi al
        eski = g["eski_fiyat"]
        try:
            g = google_kucuk_sehir_detay(models, search, g)
        except Exception as hata:
            print(f"  Kucuk sehir detay hata ({type(hata).__name__}: {hata})")
            continue
        g["eski_fiyat"] = eski
    bolumler["kucuk"].append(g)

# Sıralama: her bölümde Kasım önce, sonra öncelikli, sonra fiyat
bolumler["ryanair"] = sirala(bolumler["ryanair"], lambda g: g.get("oncelikli"))
bolumler["google"] = sirala(bolumler["google"], lambda g: g.get("oncelikli"))
bolumler["kucuk"] = sirala(bolumler["kucuk"])

BASLIKLAR = {
    "ryanair": "🟦 Ryanair",
    "google": "🟪 Wizz Air / diğer",
    "kucuk": "🏘️ Küçük şehir rotaları",
}


def mesajlara_bol(bloklar):
    """Blokları ntfy sınırına sığacak şekilde birden fazla mesaja böler."""
    mesajlar, simdiki = [], []
    for b in bloklar:
        aday = "\n\n".join(simdiki + [b])
        if simdiki and len(aday.encode("utf-8")) > MAX_MESAJ_BAYT:
            mesajlar.append("\n\n".join(simdiki))
            simdiki = [b]
        else:
            simdiki.append(b)
    if simdiki:
        mesajlar.append("\n\n".join(simdiki))
    return mesajlar


def gonder(baslik, metin):
    print(f"\n===== {baslik} =====\n{metin}")
    if not NTFY_KONU:
        return
    istek = urllib.request.Request(
        f"https://ntfy.sh/{NTFY_KONU}",
        data=metin.encode("utf-8"),
        headers={"Title": baslik_ascii(baslik), "Tags": "airplane"},
    )
    urllib.request.urlopen(istek)
    time.sleep(1)


def baslik_ascii(metin):
    """HTTP başlığına Türkçe karakter/emoji konamaz; sadeleştir."""
    cevir = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")
    return metin.translate(cevir).encode("ascii", "ignore").decode().strip()


gonderilen = 0
for b in ("ryanair", "google", "kucuk"):
    geziler = bolumler[b]
    if not geziler:
        continue
    mesajlar = mesajlara_bol([blok(g) for g in geziler])
    for i, metin in enumerate(mesajlar, 1):
        baslik = f"{BASLIKLAR[b]}: {len(geziler)} yeni gezi"
        if len(mesajlar) > 1:
            baslik += f" ({i}/{len(mesajlar)})"
        gonder(baslik, metin)
    for g in geziler:
        hafizaya_yaz(g)
    gonderilen += len(geziler)

for g in atlanan:
    hafizaya_yaz(g)

# Tarihi geçmişleri hafızadan sil ve kaydet
bugun = date.today().isoformat()
hafiza = {k: v for k, v in hafiza.items() if v["tarih"] >= bugun}
HAFIZA_DOSYASI.write_text(json.dumps(hafiza, indent=2), encoding="utf-8")

print("")
print(f"Ryanair: {len(bolumler['ryanair'])}, Google: {len(bolumler['google'])}, "
      f"Kucuk sehir: {len(bolumler['kucuk'])} gezi bildirildi. "
      f"Sinir yuzunden atlanan: {len(atlanan)}")
if not gonderilen:
    print("Yeni bir sey yok, bildirim gonderilmedi.")
