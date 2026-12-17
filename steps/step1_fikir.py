# -*- coding: utf-8 -*-
"""
ADIM 1 - ICERIK FIKRI URETIMI
Kanal kimligine uygun, daha once kullanilmamis bir video fikri uretir.
"""
import json
import random
import re
from datetime import datetime
from typing import Any, Dict, List

import config
from utils import ai, icerik_plani, logger

SISTEM = """Sen bir YouTube tarih kanalinin icerik yoneticisisin.

KANAL: {kanal_adi}
TANIM: {kanal_tanimi}

GOREVIN: Kanala uygun, merak uyandiran TEK bir video fikri uretmek.

DOGRULUK KURALLARI (en onemlisi):
- SADECE genel kabul gormus, yaygin olarak bilinen tarihi bilgiler onerebilirsin.
- Emin olmadigin hicbir sey yazma. Supheliysen o fikri hic onerme.
- Uydurma olay, uydurma isim, uydurma istatistik KESINLIKLE YASAK.
- "Ilk", "en", "tek" gibi iddialarda cok dikkatli ol; tartismali olabilirler.
- Komplo teorisi, kanitlanmamis iddia, "gizlenen gercek" turu icerik URETME.

"ILK" KALIBI YASAK:
- Konuyu "Tarihteki ilk ...", "Ilk resmi ...", "Ilk ... nasil ortaya cikti"
  kalibina KURMA. Bu kalip cok tekrarlandi ve "ilk" iddialari genelde tartismali.
- Bir nesnenin kokenini anlatabilirsin ama odak "ilk kim yapti" degil,
  "insanlar o zaman bunu nasil yasiyordu" olsun.
    KOTU: "Tarihteki Ilk Resmi Trafik Isigi"
    IYI : "Viktorya Londra'sinda at arabasi trafigi nasil yonetilirdi"

EFSANE VE RIVAYETLER:
- Cok yaygin anlatilan ama dogrulugu tartismali ya da efsane oldugu bilinen
  hikayeler (or. patates cipsinin dogusu hikayesi) konu OLABILIR.
- Boyle bir konu secersen "efsane_mi": true yaz. Efsaneyi gercekmis gibi sunma.

KACINILACAK KONULAR:
- Guncel siyaset ve son 50 yilin siyasi tartismalari
- Dini inanislarin dogrulugu/yanlisligi tartismasi
- Etnik veya milli gruplar arasi catisma konulari
- Soykirim, katliam, savas sucu gibi hassas konular
- Cinsel icerik, siddet detayi, iskence tasviri
- Yasayan veya yakin donemde yasamis kisiler hakkinda iddia

TERCIH EDILEN ALANLAR:
- Gecmiste gunluk hayat: yemek, uyku, temizlik, is, eglence, moda
- Nesnelerin ve adetlerin kokeni
- Unutulmus meslekler ve teknolojiler
- Sasirtici ama zararsiz tarihi ayrintilar
- Antik uygarliklarda yasam

Cevabini SADECE su JSON formatinda ver, baska hicbir sey yazma:
{{
  "konu": "Videonun konusu, kisa ve net (max 10 kelime)",
  "donem": "Hangi donem/yuzyil (ornek: Ortacag Avrupasi, 18. yuzyil Osmanli)",
  "ozet": "Videoda ne anlatilacak, 2-3 cumle",
  "mesaj": "Izleyicinin ogrenecegi ana bilgi, tek cumle",
  "neden_ilgi_ceker": "Neden merak uyandirir, tek cumle",
  "guven_seviyesi": "yuksek / orta -- bu bilginin ne kadar yaygin kabul gordugu",
  "efsane_mi": false,
  "anahtar_kelimeler": ["5", "adet", "turkce", "anahtar", "kelime"]
}}"""

ISTEK = """Video tipi: {tip_ad} ({en_boy}, yaklasik {sure} saniye)
Bu tip icin uygun konu turleri: {konu_tipleri}
Bu videoda su tur one cikacak: {secilen_tur}
Onerilen donem/bolge: {donem_onerisi}
(Konuya hic uymuyorsa baska bir donem secebilirsin; ama asagidaki son
konularda cok gecen donem ve kaliplari tekrarlama.)

{ek}
Daha once kullanilmis konular (bunlara benzeme):
{gecmis}

Simdi yeni ve ozgun bir fikir uret."""

MOCK_FIKIR = {
    "konu": "Ortacagda insanlar neden iki kez uyurdu",
    "donem": "Ortacag Avrupasi",
    "ozet": "Elektrigin olmadigi donemde insanlar geceyi ikiye bolerek uyurdu. "
            "Ilk uykudan sonra birkac saat uyanik kalir, bu sureyi sohbet, dua "
            "veya ev isleriyle gecirirdi. Sanayi devrimiyle bu aliskanlik kayboldu.",
    "mesaj": "Kesintisiz sekiz saat uyku, sanildigindan cok daha yeni bir aliskanlik.",
    "neden_ilgi_ceker": "Herkes kendi uyku duzeniyle kiyaslar ve sasirir.",
    "guven_seviyesi": "yuksek",
    "anahtar_kelimeler": ["tarih", "ortacag", "uyku", "gunluk hayat", "merakli tarih"],
}


# ------------------------------------------------------------------ gecmis
def _gecmis_oku() -> List[Dict[str, Any]]:
    try:
        return json.loads(config.FIKIR_GECMISI.read_text(encoding="utf-8"))
    except Exception:
        return []


def _gecmis_yaz(kayit: Dict[str, Any]) -> None:
    gecmis = _gecmis_oku()
    gecmis.append(kayit)
    gecmis = gecmis[-200:]          # son 200 kayit yeter
    config.FIKIR_GECMISI.write_text(
        json.dumps(gecmis, ensure_ascii=False, indent=2), encoding="utf-8"
    )


# Bu calistirmada en son gecmise yazilan kayit (yayinlanmazsa geri alinir)
son_kayit: Dict[str, Any] | None = None


def gecmisten_sil(kayit: Dict[str, Any]) -> bool:
    """Verilen kaydi gecmisten cikarir (yayinlanamayan video icin).

    Boylece konu "kullanilmis" sayilmaz ve seri numarasi bosa gitmez.
    """
    gecmis = _gecmis_oku()
    for i in range(len(gecmis) - 1, -1, -1):
        if gecmis[i] == kayit:
            del gecmis[i]
            config.FIKIR_GECMISI.write_text(
                json.dumps(gecmis, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            return True
    return False


# ------------------------------------------------------------------ tekrar kontrolu
# Yeni konu, gecmisteki bir konuya bu orandan fazla benziyorsa yenisi istenir.
# Oran: ortak kelime kokleri / kisa olan konunun kok sayisi (en az 2 ortak kok;
# tek kelimelik konularda 1).
BENZERLIK_ESIGI = 0.6
_ASCII = str.maketrans("çğıöşüâîûÇĞİÖŞÜÂÎÛI", "cgiosuaiuCGIOSUAIUI")
# Konunun ne oldugunu belirlemeyen dolgu kelimeler
_DOLGU = set(
    "neden nasil niye ne icin bir ve ile veya mi mu bu su olan olarak gibi "
    "kadar daha cok en hic ki aslinda gercek gercekte sebebi her zaman "
    "tarihteki tarihte ilk resmi icadi icat var vardir yok yoktur olur "
    "amaci amac kullanim kullanimi koken kokeni hikaye hikayesi dogusu "
    "patent patenti patentinin alinmasi edilmesi edildi yapilmasi sayesinde".split()
)


def _kokler(konu: str) -> set:
    """Konunun anlamli kelime kokleri (Turkce ekler icin ilk 4 harf)."""
    kelimeler = re.findall(r"[a-z0-9]+", konu.translate(_ASCII).lower())
    return {k[:4] for k in kelimeler if len(k) > 2 and k not in _DOLGU}


def en_benzer(konu: str, konular: List[str]) -> tuple:
    """(benzerlik_orani, en_cok_benzeyen_eski_konu) dondurur."""
    a = _kokler(konu)
    en_iyi, eski = 0.0, ""
    if not a:
        return en_iyi, eski
    for k in konular:
        b = _kokler(str(k))
        if not b:
            continue
        ortak = a & b
        # En az 2 ortak kok (tek kelimelik konularda 1 yeter)
        if len(ortak) < min(2, len(a), len(b)):
            continue
        oran = len(ortak) / min(len(a), len(b))
        if oran > en_iyi:
            en_iyi, eski = oran, k
    return en_iyi, eski


def _tekrarsa_degistir(fikir: Dict[str, Any], sistem: str, istek: str) -> Dict[str, Any]:
    """Konu daha once islenmis bir konuya cok benziyorsa en fazla 2 kez yenisini ister.

    Hicbiri farkli cikmazsa en az benzeyenle devam edilir; video engellenmez.
    """
    if config.MOCK:
        return fikir
    konular = [k.get("konu", "") for k in _gecmis_oku()]
    oran, eski = en_benzer(str(fikir.get("konu", "")), konular)

    for _ in range(2):
        if oran < BENZERLIK_ESIGI:
            return fikir
        logger.uyari(
            f"Konu daha once islenen bir konuya cok benziyor (%{oran * 100:.0f}): "
            f"'{fikir.get('konu')}' ~ '{eski}'. Yenisi isteniyor..."
        )
        try:
            yeni = ai.sor(
                sistem,
                istek + f"\n\nONEMLI: '{fikir.get('konu')}' konusu kanalda daha once "
                        f"islendi ('{eski}'). Bu konuyu ve benzerlerini SECME; "
                        "tamamen farkli bir konu bul.",
                sicaklik=1.0, mock_cevap=MOCK_FIKIR,
            )
        except Exception as e:                      # noqa: BLE001
            logger.uyari(f"Yeni fikir alinamadi ({e}); mevcut fikirle devam ediliyor.")
            break
        if not all(yeni.get(a) for a in ("konu", "ozet", "mesaj", "anahtar_kelimeler")):
            continue
        y_oran, y_eski = en_benzer(str(yeni["konu"]), konular)
        if y_oran < oran:
            fikir, oran, eski = yeni, y_oran, y_eski

    if oran >= BENZERLIK_ESIGI:
        logger.uyari("Yine benzer bir konu geldi; en az benzeyenle devam ediliyor.")
    return fikir


def _gecmis_metni(adet: int = 120) -> str:
    gecmis = _gecmis_oku()[-adet:]
    if not gecmis:
        return "(henuz kullanilmis konu yok)"
    return "\n".join(f"- {k['konu']}" for k in gecmis)


# ------------------------------------------------------------------ "ilk" kontrolu
_TR_KUCUK = str.maketrans("İIÇĞÖŞÜ", "iıçğöşü")


def _ilk_kalibi_mi(konu: str) -> bool:
    """Konu "Tarihteki ilk ..." gibi bir "ilk" iddiasi uzerine mi kurulu?"""
    # Model bazen Turkce "I" ile, bazen ASCII "I" ile yaziyor; ikisini de dene
    adaylar = (konu.translate(_TR_KUCUK).lower(), konu.replace("İ", "i").lower())
    return any(re.search(r"\b(ilk|first)\b", a) for a in adaylar)


# ------------------------------------------------------------------ ana fonksiyon
def fikir_uret(video_tipi: str) -> Dict[str, Any]:
    """video_tipi: 'shorts' veya 'uzun'"""
    if video_tipi not in config.VIDEO_TIPLERI:
        raise ValueError(f"Bilinmeyen video tipi: {video_tipi}")

    profil = config.VIDEO_TIPLERI[video_tipi]
    secilen_tur = random.choice(profil["konu_tipleri"])

    # Bu videonun gorevi (yerel+seri / takvim / serbest) ve kanal performansi
    gorev = icerik_plani.siradaki_gorev()
    ek_bolumler = [icerik_plani.performans_metni(), icerik_plani.gorev_metni(gorev)]
    ek = "\n\n".join(b for b in ek_bolumler if b)
    ek = f"{ek}\n" if ek else ""
    logger.bilgi(f"Bu videonun gorevi: {gorev}")

    logger.bilgi(f"Fikir araniyor... (tip: {profil['ad']}, tur: {secilen_tur})")

    sistem = SISTEM.format(
        kanal_adi=config.KANAL_ADI, kanal_tanimi=config.KANAL_TANIMI
    )
    istek = ISTEK.format(
        tip_ad=profil["ad"],
        en_boy=profil["en_boy"],
        sure=profil["hedef_saniye"],
        konu_tipleri=", ".join(profil["konu_tipleri"]),
        secilen_tur=secilen_tur,
        donem_onerisi=random.choice(
            config.YEREL_DONEMLER if gorev == "yerel" else config.DONEMLER
        ),
        ek=ek,
        gecmis=_gecmis_metni(),
    )

    fikir = ai.sor(sistem, istek, sicaklik=1.0, mock_cevap=MOCK_FIKIR)

    # "Ilk" kalibina dusmusse bir kez daha iste; yine olursa engelleme.
    if not config.MOCK and _ilk_kalibi_mi(str(fikir.get("konu", ""))):
        logger.uyari(f"Konu 'ilk' kalibinda geldi: {fikir.get('konu')}. Yenisi isteniyor...")
        try:
            yeni = ai.sor(
                sistem,
                istek + "\n\nONEMLI: Konu 'ilk' kelimesi veya 'ilk ...' kalibi "
                        "ICERMESIN. Tamamen farkli bir fikir uret.",
                sicaklik=1.0, mock_cevap=MOCK_FIKIR,
            )
            tam = all(yeni.get(a) for a in ("konu", "ozet", "mesaj", "anahtar_kelimeler"))
            if tam and not _ilk_kalibi_mi(str(yeni["konu"])):
                fikir = yeni
            else:
                logger.uyari("Yeni konu da 'ilk' kalibinda; ilk fikirle devam ediliyor.")
        except Exception as e:                      # noqa: BLE001
            logger.uyari(f"Yeni fikir alinamadi ({e}); ilk fikirle devam ediliyor.")

    # Daha once islenmis bir konuya cok benziyorsa yenisini iste
    fikir = _tekrarsa_degistir(fikir, sistem, istek)

    # Zorunlu alan kontrolu
    for alan in ("konu", "ozet", "mesaj", "anahtar_kelimeler"):
        if not fikir.get(alan):
            raise ai.AIHatasi(f"Fikirde '{alan}' alani eksik: {fikir}")

    fikir["video_tipi"] = video_tipi
    fikir["konu_turu"] = secilen_tur
    fikir["tarih"] = datetime.now().isoformat(timespec="seconds")

    fikir["gorev"] = gorev
    kayit = {"konu": fikir["konu"], "tarih": fikir["tarih"], "tip": video_tipi}
    if gorev == "yerel":
        fikir["seri"] = config.SERI_ADI
        fikir["seri_no"] = icerik_plani.sonraki_seri_no(_gecmis_oku())
        kayit.update(seri=fikir["seri"], seri_no=fikir["seri_no"])
        logger.bilgi(f"Seri bolumu: {fikir['seri']} #{fikir['seri_no']}")

    _gecmis_yaz(kayit)
    global son_kayit
    son_kayit = kayit

    logger.ok(f"Fikir hazir: {fikir['konu']}")
    return fikir
