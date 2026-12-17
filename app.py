from datetime import date, datetime
import os
import smtplib
import sqlite3
from email import encoders
from email.mime.base import MIMEBase
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import pandas as pd
import plotly.express as px
import streamlit as st
from cpm_engine import cpm_hesapla, varsayilan_gorevler

st.set_page_config(
    page_title="WBSProject - Denetim & Aylık Veri Portalı", layout="wide"
)

DB_PATH = "denetim_sistemi.db"
UPLOAD_DIR = "yuklenen_evraklar"
os.makedirs(UPLOAD_DIR, exist_ok=True)

AYLAR = [
    (1, "01 - Ocak"),
    (2, "02 - Şubat"),
    (3, "03 - Mart"),
    (4, "04 - Nisan"),
    (5, "05 - Mayıs"),
    (6, "06 - Haziran"),
    (7, "07 - Temmuz"),
    (8, "08 - Ağustos"),
    (9, "09 - Eylül"),
    (10, "10 - Ekim"),
    (11, "11 - Kasım"),
    (12, "12 - Aralık"),
]
AY_SOZLUGU = dict(AYLAR)

VARSAYILAN_FIRMALAR = [
    {"kod": "firma_a", "unvan": "Alfa Tam Tasdik A.Ş.", "donem": "2026-12"},
    {"kod": "firma_b", "unvan": "Beta İmalat ve Tic. Ltd.", "donem": "2026-12"},
    {"kod": "firma_c", "unvan": "Gamma Dış Ticaret A.Ş.", "donem": "2026-12"},
]

VARSAYILAN_KULLANICILAR = {
    "a": {"sifre": "1234", "firma_kod": "firma_a"},
    "b": {"sifre": "1234", "firma_kod": "firma_b"},
    "c": {"sifre": "1234", "firma_kod": "firma_c"},
}


def donem_olustur(yil: int, ay: int) -> str:
  return f"{int(yil)}-{int(ay):02d}"


def donem_etiketi(donem: str) -> str:
  try:
    parca = str(donem).split("-")
    y = parca[0]
    a = int(parca[1])
    return f"{AY_SOZLUGU.get(a, parca[1])} {y}"
  except Exception:
    return str(donem)


def get_conn():
  conn = sqlite3.connect(DB_PATH, check_same_thread=False)
  conn.row_factory = sqlite3.Row
  return conn


def firma_icin_gorev_olustur(conn, firma_kod: str, donem: str):
  cur = conn.cursor()
  mevcut = cur.execute(
      "SELECT COUNT(*) AS cnt FROM tasks WHERE firma_kod = ? AND donem = ?",
      (firma_kod, donem),
  ).fetchone()["cnt"]
  if mevcut == 0:
    df_v = varsayilan_gorevler()
    for _, r in df_v.iterrows():
      cur.execute(
          """
                INSERT INTO tasks (
                    firma_kod, donem, task_id, gorev, sure, oncul,
                    ilerleme, sorumlu, son_guncelleyen, not_alani, son_ek_dosya
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
          (
              firma_kod,
              donem,
              str(r["id"]),
              str(r["gorev"]),
              int(r["sure"] if pd.notna(r["sure"]) else 0),
              str(r.get("oncul", "") or ""),
              int(
                  r["ilerleme"]
                  if "ilerleme" in r and pd.notna(r["ilerleme"])
                  else 0
              ),
              "Atanmadı",
              "-",
              "",
              "",
          ),
      )


def init_db():
  conn = get_conn()
  cur = conn.cursor()

  cur.execute("""
        CREATE TABLE IF NOT EXISTS firmalar (
            kod TEXT PRIMARY KEY,
            unvan TEXT NOT NULL,
            donem TEXT NOT NULL
        )
    """)

  cur.execute("""
        CREATE TABLE IF NOT EXISTS kullanicilar (
            kullanici_adi TEXT PRIMARY KEY,
            sifre TEXT NOT NULL,
            firma_kod TEXT NOT NULL
        )
    """)

  cur.execute("""
        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            firma_kod TEXT NOT NULL,
            donem TEXT NOT NULL,
            task_id TEXT NOT NULL,
            gorev TEXT NOT NULL,
            sure INTEGER NOT NULL,
            oncul TEXT DEFAULT '',
            ilerleme INTEGER DEFAULT 0,
            sorumlu TEXT DEFAULT 'Atanmadı',
            son_guncelleyen TEXT DEFAULT '-',
            not_alani TEXT DEFAULT '',
            son_ek_dosya TEXT DEFAULT ''
        )
    """)

  cur.execute("""
        CREATE TABLE IF NOT EXISTS bulgular (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            firma_kod TEXT NOT NULL,
            donem TEXT NOT NULL,
            baslik TEXT NOT NULL,
            ilgili_adim TEXT NOT NULL,
            oncelik TEXT NOT NULL,
            aciklama TEXT NOT NULL,
            durum TEXT NOT NULL DEFAULT 'Açık',
            firma_yaniti TEXT DEFAULT '',
            firma_ek_dosya TEXT DEFAULT '',
            olusturan TEXT NOT NULL,
            olusturma_zamani TEXT NOT NULL,
            guncelleme_zamani TEXT NOT NULL
        )
    """)

  cur.execute("""
        CREATE TABLE IF NOT EXISTS islem_gecmisi (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            zaman TEXT NOT NULL,
            firma_kod TEXT NOT NULL,
            donem TEXT DEFAULT '',
            kullanici TEXT NOT NULL,
            hedef_id TEXT NOT NULL,
            islem TEXT NOT NULL,
            detay TEXT NOT NULL
        )
    """)

  # Eski veritabanı varsa islem_gecmisi tablosuna donem sütununu güvenle ekle
  kolonlar = [
      r["name"]
      for r in cur.execute("PRAGMA table_info(islem_gecmisi)").fetchall()
  ]
  if "donem" not in kolonlar:
    cur.execute("ALTER TABLE islem_gecmisi ADD COLUMN donem TEXT DEFAULT ''")

  for firma in VARSAYILAN_FIRMALAR:
    cur.execute(
        """
            INSERT OR IGNORE INTO firmalar (kod, unvan, donem)
            VALUES (?, ?, ?)
            """,
        (firma["kod"], firma["unvan"], firma["donem"]),
    )

  for k_adi, k_bilgi in VARSAYILAN_KULLANICILAR.items():
    cur.execute(
        """
            INSERT OR IGNORE INTO kullanicilar (kullanici_adi, sifre, firma_kod)
            VALUES (?, ?, ?)
            """,
        (k_adi, k_bilgi["sifre"], k_bilgi["firma_kod"]),
    )

  firmalar_db = cur.execute("SELECT kod, donem FROM firmalar").fetchall()
  for frow in firmalar_db:
    firma_icin_gorev_olustur(conn, str(frow["kod"]), str(frow["donem"]))

  conn.commit()
  conn.close()


def firmalari_getir() -> list[dict[str, str]]:
  conn = get_conn()
  rows = conn.execute(
      "SELECT kod, unvan, donem FROM firmalar ORDER BY kod ASC"
  ).fetchall()
  conn.close()
  return [
      {"kod": str(r["kod"]), "unvan": str(r["unvan"]), "donem": str(r["donem"])}
      for r in rows
  ]


def kullanicilari_getir() -> dict[str, dict[str, str]]:
  sonuc: dict[str, dict[str, str]] = {}
  conn = get_conn()
  rows = conn.execute(
      "SELECT kullanici_adi, sifre, firma_kod FROM kullanicilar"
  ).fetchall()
  conn.close()
  for r in rows:
    sonuc[str(r["kullanici_adi"])] = {
        "sifre": str(r["sifre"]),
        "firma_kod": str(r["firma_kod"]),
    }

  try:
    secret_users = st.secrets.get("USERS", {})
    if secret_users:
      for k_adi, val in secret_users.items():
        if isinstance(val, dict):
          sonuc[str(k_adi)] = {
              "sifre": str(val.get("password", "")),
              "firma_kod": str(val.get("firma_kod", k_adi)),
          }
        else:
          sonuc[str(k_adi)] = {
              "sifre": str(val),
              "firma_kod": str(k_adi),
          }
  except Exception:
    pass
  return sonuc


def yeni_firma_olustur(
    firma_kod: str,
    unvan: str,
    donem: str,
    kullanici_adi: str,
    sifre: str,
) -> tuple[bool, str]:
  fkod = firma_kod.strip().lower().replace(" ", "_")
  f_unvan = unvan.strip()
  f_donem = donem.strip() or "2026-12"
  k_adi = kullanici_adi.strip()
  k_sifre = sifre.strip()

  if not fkod or not f_unvan or not k_adi or not k_sifre:
    return (
        False,
        "Firma kodu, ünvan, kullanıcı adı ve şifre alanları zorunludur.",
    )

  if k_adi.lower() == "admin":
    return False, "'admin' kullanıcı adı yöneticiye ayrılmıştır."

  conn = get_conn()
  cur = conn.cursor()

  if cur.execute("SELECT 1 FROM firmalar WHERE kod = ?", (fkod,)).fetchone():
    conn.close()
    return False, f"'{fkod}' firma kodu zaten kayıtlı."

  if cur.execute(
      "SELECT 1 FROM kullanicilar WHERE kullanici_adi = ?", (k_adi,)
  ).fetchone():
    conn.close()
    return False, f"'{k_adi}' kullanıcı adı zaten kullanımda."

  cur.execute(
      "INSERT INTO firmalar (kod, unvan, donem) VALUES (?, ?, ?)",
      (fkod, f_unvan, f_donem),
  )
  cur.execute(
      "INSERT INTO kullanicilar (kullanici_adi, sifre, firma_kod) VALUES (?, ?,"
      " ?)",
      (k_adi, k_sifre, fkod),
  )
  firma_icin_gorev_olustur(conn, fkod, f_donem)
  conn.commit()
  conn.close()

  log_ekle(
      fkod,
      "admin",
      fkod,
      "Yeni Firma Açılışı",
      f"Ünvan: {f_unvan} | Dönem: {f_donem} | Kullanıcı: {k_adi}",
      donem=f_donem,
  )
  return (
      True,
      f"'{f_unvan}' ({fkod}) açıldı. Giriş kullanıcı adı: '{k_adi}'",
  )


def log_ekle(
    firma_kod: str,
    kullanici: str,
    hedef_id: str,
    islem: str,
    detay: str,
    donem: str = "",
):
  conn = get_conn()
  conn.execute(
      """
        INSERT INTO islem_gecmisi (zaman, firma_kod, donem, kullanici, hedef_id, islem, detay)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
      (
          datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
          firma_kod,
          donem,
          kullanici,
          hedef_id,
          islem,
          detay,
      ),
  )
  conn.commit()
  conn.close()


def gmail_gonder(
    konu: str,
    icerik: str,
    ek_dosya_adi: str | None = None,
    ek_dosya_icerik: bytes | None = None,
) -> tuple[bool, str]:
  try:
    gonderen = st.secrets["EMAIL_SENDER"]
    uygulama_sifresi = st.secrets["EMAIL_PASSWORD"]
    alici = st.secrets["EMAIL_RECEIVER"]
  except Exception:
    return False, "Gmail secrets tanımlı değil (yerel/test modunda kayıt alındı)."

  try:
    msg = MIMEMultipart()
    msg["From"] = gonderen
    msg["To"] = alici
    msg["Subject"] = konu
    msg.attach(MIMEText(icerik, "plain", "utf-8"))

    if ek_dosya_adi and ek_dosya_icerik is not None:
      parca = MIMEBase("application", "octet-stream")
      parca.set_payload(ek_dosya_icerik)
      encoders.encode_base64(parca)
      guvenli_ad = os.path.basename(ek_dosya_adi)
      parca.add_header(
          "Content-Disposition", f'attachment; filename="{guvenli_ad}"'
      )
      msg.attach(parca)

    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
      server.login(gonderen, uygulama_sifresi)
      server.sendmail(gonderen, alici, msg.as_string())

    return True, f"E-posta gönderildi ({alici})."
  except Exception as e:
    return False, f"E-posta gönderim hatası: {e}"


def firma_unvan_bul(firma_kod: str, firmalar_listesi: list[dict[str, str]]) -> str:
  for f in firmalar_listesi:
    if f["kod"] == firma_kod:
      return f["unvan"]
  return firma_kod


def dosya_kaydet(firma_kod: str, donem: str, yuklenen_dosya) -> str:
  klasor = os.path.join(UPLOAD_DIR, firma_kod, donem)
  os.makedirs(klasor, exist_ok=True)
  zaman_etiketi = datetime.now().strftime("%Y%m%d_%H%M%S")
  temiz_ad = os.path.basename(yuklenen_dosya.name)
  hedef_yol = os.path.join(klasor, f"{zaman_etiketi}_{temiz_ad}")
  with open(hedef_yol, "wb") as f:
    f.write(yuklenen_dosya.getvalue())
  return hedef_yol


def get_tasks_df(firma_kod: str, donem: str) -> pd.DataFrame:
  # Seçili ay için görev satırı yoksa o ay için varsayılan görevleri aç
  conn = get_conn()
  firma_icin_gorev_olustur(conn, firma_kod, donem)
  conn.commit()
  df = pd.read_sql_query(
      """
        SELECT id AS pk_id, firma_kod, donem, task_id AS id, gorev, sure, oncul,
               ilerleme, sorumlu, son_guncelleyen, not_alani, son_ek_dosya
        FROM tasks
        WHERE firma_kod = ? AND donem = ?
        ORDER BY id ASC
        """,
      conn,
      params=(firma_kod, donem),
  )
  conn.close()
  return df


def get_bulgular_df(
    firma_kod: str | None = None, donem: str | None = None
) -> pd.DataFrame:
  conn = get_conn()
  if firma_kod and donem:
    df = pd.read_sql_query(
        "SELECT * FROM bulgular WHERE firma_kod = ? AND donem = ? ORDER BY id"
        " DESC",
        conn,
        params=(firma_kod, donem),
    )
  elif firma_kod:
    df = pd.read_sql_query(
        "SELECT * FROM bulgular WHERE firma_kod = ? ORDER BY id DESC",
        conn,
        params=(firma_kod,),
    )
  elif donem:
    df = pd.read_sql_query(
        "SELECT * FROM bulgular WHERE donem = ? ORDER BY id DESC",
        conn,
        params=(donem,),
    )
  else:
    df = pd.read_sql_query("SELECT * FROM bulgular ORDER BY id DESC", conn)
  conn.close()
  return df


def get_log_df(
    firma_kod: str | None = None, donem: str | None = None
) -> pd.DataFrame:
  conn = get_conn()
  if firma_kod and donem:
    df = pd.read_sql_query(
        """
            SELECT zaman AS Zaman, firma_kod AS Firma, donem AS Dönem, kullanici AS Kullanıcı,
                   hedef_id AS Kayıt, islem AS İşlem, detay AS Detay
            FROM islem_gecmisi
            WHERE firma_kod = ? AND donem = ?
            ORDER BY id DESC
            """,
        conn,
        params=(firma_kod, donem),
    )
  elif firma_kod:
    df = pd.read_sql_query(
        """
            SELECT zaman AS Zaman, firma_kod AS Firma, donem AS Dönem, kullanici AS Kullanıcı,
                   hedef_id AS Kayıt, islem AS İşlem, detay AS Detay
            FROM islem_gecmisi
            WHERE firma_kod = ?
            ORDER BY id DESC
            """,
        conn,
        params=(firma_kod,),
    )
  else:
    df = pd.read_sql_query(
        """
            SELECT zaman AS Zaman, firma_kod AS Firma, donem AS Dönem, kullanici AS Kullanıcı,
                   hedef_id AS Kayıt, islem AS İşlem, detay AS Detay
            FROM islem_gecmisi
            ORDER BY id DESC
            """,
        conn,
    )
  conn.close()
  return df


init_db()
aktif_firmalar = firmalari_getir()

# --- Oturum Durumu ---
if "oturum_rol" not in st.session_state:
  st.session_state.oturum_rol = None  # Sadece "admin" veya "firma"
if "oturum_kullanici" not in st.session_state:
  st.session_state.oturum_kullanici = None
if "aktif_firma" not in st.session_state:
  st.session_state.aktif_firma = (
      aktif_firmalar[0]["kod"] if aktif_firmalar else "firma_a"
  )
if "secili_yil" not in st.session_state:
  st.session_state.secili_yil = 2026
if "secili_ay" not in st.session_state:
  st.session_state.secili_ay = 12

# --- Giriş Kapısı ---
if st.session_state.oturum_rol is None:
  st.title("WBSProject — Denetim ve Veri Giriş Portalı")
  st.caption("Yönetici veya firma kullanıcı adı ve şifrenizle giriş yapın.")

  with st.form("portal_giris_formu"):
    k_adi = st.text_input("Kullanıcı Adı").strip()
    sifre = st.text_input("Şifre", type="password")
    giris_btn = st.form_submit_button("Giriş Yap")

    if giris_btn:
      admin_sifre = str(st.secrets.get("ADMIN_PASSWORD", "1234"))
      kullanicilar = kullanicilari_getir()

      if k_adi == "admin" and sifre == admin_sifre:
        st.session_state.oturum_rol = "admin"
        st.session_state.oturum_kullanici = "admin"
        st.rerun()
      elif k_adi in kullanicilar and sifre == kullanicilar[k_adi]["sifre"]:
        st.session_state.oturum_rol = "firma"
        st.session_state.oturum_kullanici = k_adi
        st.session_state.aktif_firma = kullanicilar[k_adi]["firma_kod"]
        st.rerun()
      else:
        st.error("Kullanıcı adı veya şifre hatalı.")
  st.stop()


# --- Sol Menü (Yıl & Ay Seçimi + Çıkış) ---
with st.sidebar:
  st.title("WBSProject Denetim")
  st.caption(
      "Kullanıcı:"
      f" `{st.session_state.oturum_kullanici}` ({st.session_state.oturum_rol})"
  )

  if st.session_state.oturum_rol == "admin":
    firma_kodlari = [f["kod"] for f in aktif_firmalar]
    secilen_firma = st.selectbox(
        "Firma / Mükellef",
        options=firma_kodlari,
        index=(
            firma_kodlari.index(st.session_state.aktif_firma)
            if st.session_state.aktif_firma in firma_kodlari
            else 0
        ),
        format_func=lambda k: f"{k} — {firma_unvan_bul(k, aktif_firmalar)}",
    )
    st.session_state.aktif_firma = secilen_firma
  else:
    secilen_firma = st.session_state.aktif_firma
    st.caption(f"Firma: **{firma_unvan_bul(secilen_firma, aktif_firmalar)}**")

  st.divider()
  st.markdown("### Yıl ve Ay Dönemi")
  yillar = [2024, 2025, 2026, 2027]
  sec_yil = st.selectbox(
      "Yıl",
      options=yillar,
      index=(
          yillar.index(st.session_state.secili_yil)
          if st.session_state.secili_yil in yillar
          else 2
      ),
  )
  ay_numaralari = [a[0] for a in AYLAR]
  sec_ay = st.selectbox(
      "Ay",
      options=ay_numaralari,
      index=(
          ay_numaralari.index(st.session_state.secili_ay)
          if st.session_state.secili_ay in ay_numaralari
          else 11
      ),
      format_func=lambda a: AY_SOZLUGU[a],
  )
  st.session_state.secili_yil = sec_yil
  st.session_state.secili_ay = sec_ay
  aktif_donem = donem_olustur(sec_yil, sec_ay)
  st.caption(f"Aktif Dönem: **{donem_etiketi(aktif_donem)}** (`{aktif_donem}`)")

  baslangic_tarihi = date(sec_yil, sec_ay, 1)

  st.divider()
  if st.button("Çıkış Yap"):
    st.session_state.oturum_rol = None
    st.session_state.oturum_kullanici = None
    st.rerun()


# =========================================================
# 1. FİRMA EKRANI (SEÇİLİ AY / YILA GÖRE YÜKLEME & BULGULAR)
# =========================================================
if st.session_state.oturum_rol == "firma":
  unvan = firma_unvan_bul(secilen_firma, aktif_firmalar)
  st.title(f"{unvan} — {donem_etiketi(aktif_donem)} Veri & Bulgu Ekranı")
  st.caption(
      f"Firma Kodu: `{secilen_firma}` | Dönem Kodu: `{aktif_donem}` — Seçtiğiniz"
      " aya göre yükleme ve bulgu işlemleri yapılır."
  )

  # Hızlı ay geçiş butonları
  st.markdown("**Hızlı Ay Seçimi:**")
  ay_btn_cols = st.columns(6)
  for idx_a, (a_no, a_ad) in enumerate(AYLAR):
    with ay_btn_cols[idx_a % 6]:
      isaret = "▶ " if a_no == sec_ay else ""
      if st.button(
          f"{isaret}{a_ad[:6]}",
          key=f"firma_ay_btn_{a_no}",
          use_container_width=True,
      ):
        st.session_state.secili_ay = a_no
        st.rerun()

  df_tasks = get_tasks_df(secilen_firma, aktif_donem)
  df_firma_bulgu = get_bulgular_df(secilen_firma, aktif_donem)

  acik_bulgu_sayisi = (
      int((df_firma_bulgu["durum"] != "Kapandı").sum())
      if not df_firma_bulgu.empty
      else 0
  )

  m1, m2, m3 = st.columns(3)
  m1.metric("Dönem Adımı", len(df_tasks))
  m2.metric(
      "Ort. İlerleme",
      f"%{df_tasks['ilerleme'].mean():.1f}" if not df_tasks.empty else "%0.0",
  )
  m3.metric("Bu Ay Açık Bulgu", acik_bulgu_sayisi)

  sekme_bulgu, sekme_gorev = st.tabs([
      f"{donem_etiketi(aktif_donem)} Bulguları ({len(df_firma_bulgu)})",
      f"{donem_etiketi(aktif_donem)} Veri & Evrak Yükleme",
  ])

  with sekme_bulgu:
    st.subheader(
        f"{donem_etiketi(aktif_donem)} — Denetçiden Firmanıza Düşen Bulgular"
    )
    if df_firma_bulgu.empty:
      st.info(
          f"{donem_etiketi(aktif_donem)} dönemi için açılmış bir bulgu"
          " bulunmuyor."
      )
    else:
      for _, b_row in df_firma_bulgu.iterrows():
        bid = int(b_row["id"])
        durum_rozet = "✅" if b_row["durum"] == "Kapandı" else "⚠️"
        kart_baslik = (
            f"{durum_rozet} Bulgu #{bid} — {b_row['baslik']} "
            f"[{b_row['oncelik']} | {b_row['durum']} | {b_row['ilgili_adim']}]"
        )
        with st.expander(kart_baslik, expanded=(b_row["durum"] != "Kapandı")):
          st.write(
              f"**Dönem:** {donem_etiketi(b_row['donem'])} | **Oluşturulma:**"
              f" {b_row['olusturma_zamani']}"
          )
          st.write(f"**Denetçi Açıklaması:**\n{b_row['aciklama']}")
          if b_row["firma_yaniti"]:
            st.info(f"**Mevcut Firma Yanıtı:** {b_row['firma_yaniti']}")
          if b_row["firma_ek_dosya"]:
            st.caption(f"Yüklenen Ek Evrak: `{b_row['firma_ek_dosya']}`")

          with st.form(key=f"firma_yanit_form_{bid}"):
            yeni_yanit = st.text_area(
                "Firma Açıklaması / Mutabakat Notu",
                value=str(b_row["firma_yaniti"] or ""),
                height=80,
            )
            yeni_durum = st.selectbox(
                "Bulgu Durumu",
                options=[
                    "Açık",
                    "Mükellef Cevabı Bekleniyor",
                    "İncelenmek Üzere Cevaplandı",
                ],
                index=(
                    2 if b_row["durum"] == "İncelenmek Üzere Cevaplandı" else 1
                ),
            )
            ek_evrak = st.file_uploader(
                "Açıklamaya Ek Evrak Yükle",
                type=["pdf", "xlsx", "xls", "csv", "png", "jpg", "jpeg"],
                key=f"bulgu_uploader_{bid}",
            )
            mail_bildir = st.checkbox(
                "Yanıtı denetçiye e-posta ile bildir",
                value=True,
                key=f"b_mail_{bid}",
            )
            gonder_btn = st.form_submit_button("Yanıtı Kaydet")

            if gonder_btn:
              kaydedilen_yol = str(b_row["firma_ek_dosya"] or "")
              dosya_adi = None
              dosya_bayt = None
              if ek_evrak is not None:
                kaydedilen_yol = dosya_kaydet(
                    secilen_firma, aktif_donem, ek_evrak
                )
                dosya_adi = ek_evrak.name
                dosya_bayt = ek_evrak.getvalue()

              simdi = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
              conn = get_conn()
              conn.execute(
                  """
                                UPDATE bulgular
                                SET firma_yaniti = ?, durum = ?, firma_ek_dosya = ?, guncelleme_zamani = ?
                                WHERE id = ?
                                """,
                  (yeni_yanit, yeni_durum, kaydedilen_yol, simdi, bid),
              )
              conn.commit()
              conn.close()

              log_ekle(
                  secilen_firma,
                  unvan,
                  f"BULGU-#{bid}",
                  "Firma Yanıtı",
                  f"Durum: {yeni_durum}"
                  + (f" | Ek: {dosya_adi}" if dosya_adi else ""),
                  donem=aktif_donem,
              )
              st.success(
                  f"{donem_etiketi(aktif_donem)} — Bulgu #{bid} yanıtı"
                  " kaydedildi."
              )

              if mail_bildir:
                konu = (
                    f"[Denetim Bulgu Yanıtı | {aktif_donem}] {unvan} - Bulgu"
                    f" #{bid}: {b_row['baslik']}"
                )
                icerik = (
                    f"Firma: {unvan} ({secilen_firma})\n"
                    f"Dönem: {donem_etiketi(aktif_donem)} ({aktif_donem})\n"
                    f"Bulgu #{bid}: {b_row['baslik']}\n"
                    f"Yeni Durum: {yeni_durum}\n"
                    f"Firma Açıklaması: {yeni_yanit or '-'}\n"
                    f"Ek Dosya: {dosya_adi or '-'}\n"
                    f"Zaman: {simdi}\n"
                )
                ok, msg = gmail_gonder(konu, icerik, dosya_adi, dosya_bayt)
                st.info(msg) if ok else st.warning(msg)
              st.rerun()

  with sekme_gorev:
    st.subheader(
        f"{donem_etiketi(aktif_donem)} — Dönem Veri ve Evrak Yükleme"
    )
    conn = get_conn()
    task_rows = conn.execute(
        "SELECT * FROM tasks WHERE firma_kod = ? AND donem = ? ORDER BY id"
        " ASC",
        (secilen_firma, aktif_donem),
    ).fetchall()
    conn.close()

    for trow in task_rows:
      pk_id = int(trow["id"])
      tid = str(trow["task_id"] or "")
      g_adi = str(trow["gorev"] or "")
      m_ilerleme = int(trow["ilerleme"] if trow["ilerleme"] is not None else 0)
      m_sure = int(trow["sure"] if trow["sure"] is not None else 0)
      m_sorumlu = str(trow["sorumlu"] or "Atanmadı")
      m_not = str(trow["not_alani"] or "")
      m_ek = str(trow["son_ek_dosya"] or "")

      ikon = (
          "✅"
          if m_ilerleme == 100
          else ("🔄" if m_ilerleme > 0 else "⏳")
      )
      with st.expander(
          f"{ikon} {tid} — {g_adi} (%{m_ilerleme}) | Sorumlu: {m_sorumlu}",
          expanded=False,
      ):
        with st.form(key=f"task_form_{pk_id}"):
          c1, c2, c3 = st.columns([2, 1, 1])
          with c1:
            y_sorumlu = st.text_input("Sorumlu", value=m_sorumlu)
          with c2:
            y_sure = st.number_input(
                "Süre (Gün)", min_value=0, value=m_sure, step=1
            )
          with c3:
            y_ilerleme = st.slider(
                "İlerleme (%)",
                min_value=0,
                max_value=100,
                value=m_ilerleme,
                step=5,
            )

          y_not = st.text_area("Not / Açıklama", value=m_not, height=70)
          y_dosya = st.file_uploader(
              f"{donem_etiketi(aktif_donem)} Verisi / Evrak Yükle (Mizan,"
              " Excel, PDF, CSV, XML, Görsel)",
              type=["pdf", "xlsx", "xls", "csv", "png", "jpg", "jpeg", "xml"],
              key=f"task_up_{pk_id}",
          )
          if m_ek and y_dosya is None:
            st.caption(f"Kayıtlı Son Dosya: `{m_ek}`")

          mail_at = st.checkbox(
              "Güncellemeyi ve varsa dosyayı denetçiye mail at",
              value=(y_dosya is not None or y_ilerleme == 100),
              key=f"t_mail_{pk_id}",
          )
          kaydet_btn = st.form_submit_button("Güncelle ve Kaydet")

          if kaydet_btn:
            kayit_yolu = m_ek
            dosya_adi = None
            dosya_bayt = None
            if y_dosya is not None:
              kayit_yolu = dosya_kaydet(secilen_firma, aktif_donem, y_dosya)
              dosya_adi = y_dosya.name
              dosya_bayt = y_dosya.getvalue()

            conn = get_conn()
            conn.execute(
                """
                            UPDATE tasks
                            SET sorumlu = ?, sure = ?, ilerleme = ?, not_alani = ?,
                                son_guncelleyen = ?, son_ek_dosya = ?
                            WHERE id = ?
                            """,
                (
                    y_sorumlu,
                    int(y_sure),
                    int(y_ilerleme),
                    y_not,
                    unvan,
                    kayit_yolu,
                    pk_id,
                ),
            )
            conn.commit()
            conn.close()

            detay = f"İlerleme: %{y_ilerleme} | Süre: {int(y_sure)}g"
            if dosya_adi:
              detay += f" | Dosya: {dosya_adi}"
            log_ekle(
                secilen_firma,
                unvan,
                tid,
                "Görev / Evrak Güncelleme",
                detay,
                donem=aktif_donem,
            )
            st.success(f"{donem_etiketi(aktif_donem)} — {tid} kaydedildi.")

            if mail_at:
              konu = (
                  f"[Denetim Veri | {aktif_donem}] {unvan} - {tid}:"
                  f" %{y_ilerleme}"
              )
              icerik = (
                  f"Firma: {unvan} ({secilen_firma})\n"
                  f"Dönem: {donem_etiketi(aktif_donem)} ({aktif_donem})\n"
                  f"Görev: {tid} - {g_adi}\n"
                  f"İlerleme: %{y_ilerleme} | Süre: {int(y_sure)} gün\n"
                  f"Sorumlu: {y_sorumlu}\n"
                  f"Not: {y_not or '-'}\n"
                  f"Kaydedilen Dosya: {kayit_yolu or '-'}\n"
              )
              ok, msg = gmail_gonder(konu, icerik, dosya_adi, dosya_bayt)
              st.info(msg) if ok else st.warning(msg)
            st.rerun()


# =========================================================
# 2. YÖNETİCİ / DENETÇİ PANELİ (SADECE ADMIN + AY BAZLI VERİ)
# =========================================================
elif st.session_state.oturum_rol == "admin":
  st.title(
      f"Denetçi Paneli — {donem_etiketi(aktif_donem)} (`{aktif_donem}`)"
  )
  sec_unvan = firma_unvan_bul(secilen_firma, aktif_firmalar)

  # Aylara tıklayınca o ayın verileri düşsün diye hızlı ay şeridi
  st.markdown("**Ay Seçimi (Tıkladığınız Ayın Verileri Düşer):**")
  d_ay_cols = st.columns(6)
  for idx_a, (a_no, a_ad) in enumerate(AYLAR):
    with d_ay_cols[idx_a % 6]:
      aktif_mi = a_no == sec_ay
      etiket = f"● {a_ad[:6]}" if aktif_mi else a_ad[:6]
      if st.button(
          etiket,
          key=f"admin_ay_btn_{a_no}",
          type="primary" if aktif_mi else "secondary",
          use_container_width=True,
      ):
        st.session_state.secili_ay = a_no
        st.rerun()

  panel1, panel2, panel3 = st.tabs([
      "1. Firma Kartları & Bulgular",
      "2. Kritik Yol (CPM) & Gantt",
      "3. Evraklar & İşlem Geçmişi",
  ])

  with panel1:
    with st.expander("➕ Yeni Firma & Kullanıcı Hesabı Aç", expanded=False):
      with st.form("yeni_firma_ac_form"):
        f_col1, f_col2, f_col3 = st.columns(3)
        with f_col1:
          nf_kod = st.text_input(
              "Firma Kodu (örn: firma_d)", placeholder="firma_d"
          )
          nf_kadi = st.text_input(
              "Giriş Kullanıcı Adı (örn: d)", placeholder="d"
          )
        with f_col2:
          nf_unvan = st.text_input(
              "Firma Ünvanı", placeholder="Delta Denetim A.Ş."
          )
          nf_sifre = st.text_input("Giriş Şifresi", value="1234")
        with f_col3:
          nf_donem = st.text_input("Başlangıç Dönemi", value=aktif_donem)

        nf_btn = st.form_submit_button("Yeni Firmayı Oluştur")
        if nf_btn:
          ok_f, msg_f = yeni_firma_olustur(
              nf_kod, nf_unvan, nf_donem, nf_kadi, nf_sifre
          )
          if ok_f:
            st.success(msg_f)
            st.session_state.aktif_firma = nf_kod.strip().lower().replace(
                " ", "_"
            )
            st.rerun()
          else:
            st.error(msg_f)

    st.subheader(
        f"Firma Kartları ({donem_etiketi(aktif_donem)} Dönemi Verileri)"
    )
    ay_bulgular_tum = get_bulgular_df(donem=aktif_donem)
    kart_sutunlar = st.columns(3)

    for idx, f_info in enumerate(aktif_firmalar):
      fk = f_info["kod"]
      fu = f_info["unvan"]
      f_tasks = get_tasks_df(fk, aktif_donem)
      f_bulgular = (
          ay_bulgular_tum[ay_bulgular_tum["firma_kod"] == fk]
          if not ay_bulgular_tum.empty
          else pd.DataFrame()
      )
      acik_say = (
          int((f_bulgular["durum"] != "Kapandı").sum())
          if not f_bulgular.empty
          else 0
      )
      dosyali_adim = (
          int((f_tasks["son_ek_dosya"].fillna("") != "").sum())
          if not f_tasks.empty
          else 0
      )
      ort_il = float(f_tasks["ilerleme"].mean()) if not f_tasks.empty else 0.0

      with kart_sutunlar[idx % 3]:
        with st.container(border=True):
          st.markdown(f"### {fu}")
          st.caption(
              f"Kod: `{fk}` | Dönem: `{donem_etiketi(aktif_donem)}`"
          )
          st.metric("Bu Ay Açık Bulgu", acik_say)
          st.write(
              f"**İlerleme:** %{ort_il:.1f} | **Dosyalı Adım:**"
              f" {dosyali_adim}/{len(f_tasks)}"
          )
          if st.button("Bu Firmayı İncele", key=f"sec_firma_{fk}"):
            st.session_state.aktif_firma = fk
            st.rerun()

    st.divider()
    st.subheader(
        f"Denetim Bulguları — {sec_unvan} ({donem_etiketi(aktif_donem)})"
    )
    col_yeni, col_liste = st.columns([1, 1.4])

    with col_yeni:
      st.markdown(
          f"#### {donem_etiketi(aktif_donem)} — Yeni Bulgu Yaz (Firmanın"
          " Paneline Düşer)"
      )
      with st.form("yeni_bulgu_form"):
        b_baslik = st.text_input(
            "Bulgu Başlığı (örn: 191 İndirilecek KDV Mutabakat Farkı)"
        )
        b_adim = st.text_input(
            "İlgili Dönem / Denetim Adımı",
            value=f"{aktif_donem} - KDV / Mizan Kontrolü",
        )
        b_oncelik = st.selectbox("Öncelik", ["Yüksek", "Orta", "Düşük"])
        b_durum = st.selectbox(
            "Başlangıç Durumu", ["Açık", "Mükellef Cevabı Bekleniyor"]
        )
        b_aciklama = st.text_area(
            "Bulgu Detayı ve İstenen Açıklama / Evrak", height=110
        )
        b_mail = st.checkbox(
            "Bulguyu e-posta ile de kaydet/gönder", value=False
        )
        ekle_btn = st.form_submit_button("Bulguyu Oluştur ve Firmaya Gönder")

        if ekle_btn:
          if b_baslik.strip() and b_aciklama.strip():
            simdi = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            conn = get_conn()
            conn.execute(
                """
                            INSERT INTO bulgular (
                                firma_kod, donem, baslik, ilgili_adim, oncelik,
                                aciklama, durum, olusturan, olusturma_zamani, guncelleme_zamani
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                (
                    secilen_firma,
                    aktif_donem,
                    b_baslik.strip(),
                    b_adim.strip(),
                    b_oncelik,
                    b_aciklama.strip(),
                    b_durum,
                    "Denetçi",
                    simdi,
                    simdi,
                ),
            )
            conn.commit()
            conn.close()

            log_ekle(
                secilen_firma,
                "admin",
                b_baslik.strip(),
                "Yeni Bulgu",
                f"Öncelik: {b_oncelik} | Durum: {b_durum}",
                donem=aktif_donem,
            )
            st.success(
                f"{donem_etiketi(aktif_donem)} bulgusu kaydedildi ve firmanın"
                " paneline düştü."
            )

            if b_mail:
              konu = (
                  f"[Yeni Denetim Bulgusu | {aktif_donem}] {sec_unvan} -"
                  f" {b_baslik.strip()}"
              )
              icerik = (
                  f"Firma: {sec_unvan} ({secilen_firma})\n"
                  f"Dönem: {donem_etiketi(aktif_donem)} ({aktif_donem})\n"
                  f"Adım: {b_adim.strip()}\n"
                  f"Öncelik: {b_oncelik} | Durum: {b_durum}\n"
                  f"Açıklama: {b_aciklama.strip()}\n"
              )
              ok, msg = gmail_gonder(konu, icerik)
              st.info(msg) if ok else st.warning(msg)
            st.rerun()
          else:
            st.error("Bulgu başlığı ve açıklaması boş bırakılamaz.")

    with col_liste:
      st.markdown(
          f"#### {donem_etiketi(aktif_donem)} — Firmaya Açılan Bulgular ve"
          " Yanıtları"
      )
      f_bulgu_df = get_bulgular_df(secilen_firma, aktif_donem)
      if f_bulgu_df.empty:
        st.info(
            f"{donem_etiketi(aktif_donem)} döneminde bu firmada henüz bulgu"
            " yok."
        )
      else:
        for _, brow in f_bulgu_df.iterrows():
          bid = int(brow["id"])
          with st.expander(
              f"#{bid} — {brow['baslik']} [{brow['durum']} | {brow['oncelik']}]",
              expanded=True,
          ):
            st.write(
                f"**Adım:** {brow['ilgili_adim']} | **Güncelleme:**"
                f" {brow['guncelleme_zamani']}"
            )
            st.write(f"**Bulgu:** {brow['aciklama']}")
            st.write(
                "**Firma Yanıtı:**"
                f" {brow['firma_yaniti'] or '_Henüz yanıt verilmedi_'}"
            )
            if brow["firma_ek_dosya"]:
              st.caption(f"Firma Ek Dosyası: `{brow['firma_ek_dosya']}`")

            durum_secenekleri = [
                "Açık",
                "Mükellef Cevabı Bekleniyor",
                "İncelenmek Üzere Cevaplandı",
                "Kapandı",
            ]
            mevcut_idx = (
                durum_secenekleri.index(brow["durum"])
                if brow["durum"] in durum_secenekleri
                else 0
            )
            yeni_d = st.selectbox(
                "Durumu Güncelle",
                options=durum_secenekleri,
                index=mevcut_idx,
                key=f"admin_durum_{bid}",
            )
            if st.button("Durumu Kaydet", key=f"admin_durum_btn_{bid}"):
              simdi = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
              conn = get_conn()
              conn.execute(
                  (
                      "UPDATE bulgular SET durum = ?, guncelleme_zamani = ?"
                      " WHERE id = ?"
                  ),
                  (yeni_d, simdi, bid),
              )
              conn.commit()
              conn.close()
              log_ekle(
                  secilen_firma,
                  "admin",
                  f"BULGU-#{bid}",
                  "Durum Güncelleme",
                  f"Yeni durum: {yeni_d}",
                  donem=aktif_donem,
              )
              st.rerun()

  with panel2:
    st.subheader(
        f"Kritik Yol (CPM) ve Gantt — {sec_unvan}"
        f" ({donem_etiketi(aktif_donem)})"
    )
    df_t = get_tasks_df(secilen_firma, aktif_donem)
    if not df_t.empty:
      try:
        df_cpm = cpm_hesapla(df_t[["id", "gorev", "sure", "oncul", "ilerleme"]])
        df_cpm = df_cpm.merge(
            df_t[
                ["id", "sorumlu", "son_guncelleyen", "not_alani", "son_ek_dosya"]
            ],
            on="id",
            how="left",
        )
        toplam_gun = int(df_cpm["EF"].max())
        kritik_zincir = " -> ".join(
            df_cpm.loc[df_cpm["Kritik"] == "EVET", "id"].tolist()
        )
        k1, k2, k3 = st.columns(3)
        k1.metric("Toplam Süre", f"{toplam_gun} Gün")
        k2.metric("Kritik Yol", kritik_zincir if kritik_zincir else "-")
        k3.metric("Ortalama İlerleme", f"%{df_cpm['ilerleme'].mean():.1f}")

        ts_bas = pd.Timestamp(baslangic_tarihi)
        fig = px.timeline(
            df_cpm,
            x_start=ts_bas + pd.to_timedelta(df_cpm["ES"], unit="D"),
            x_end=ts_bas + pd.to_timedelta(df_cpm["EF"], unit="D"),
            y="gorev",
            color="Kritik",
            color_discrete_map={"EVET": "#d93025", "HAYIR": "#1a73e8"},
            hover_data=[
                "id",
                "sorumlu",
                "sure",
                "oncul",
                "ES",
                "EF",
                "Esneklik",
                "ilerleme",
                "son_ek_dosya",
            ],
        )
        fig.update_yaxes(autorange="reversed")
        fig.update_layout(height=340, margin=dict(l=10, r=10, t=25, b=10))
        st.plotly_chart(fig, use_container_width=True)
        st.dataframe(df_cpm, use_container_width=True, hide_index=True)
      except ValueError as err:
        st.error(f"CPM Hatası: {err}")
    else:
      st.info("Bu firma/dönem için görev kaydı bulunamadı.")

  with panel3:
    st.subheader(
        f"Evrak Arşivi ve İşlem Geçmişi — {sec_unvan}"
        f" ({donem_etiketi(aktif_donem)})"
    )
    df_t_evrak = get_tasks_df(secilen_firma, aktif_donem)
    evrakli = (
        df_t_evrak[df_t_evrak["son_ek_dosya"].fillna("") != ""]
        if not df_t_evrak.empty
        else pd.DataFrame()
    )
    if not evrakli.empty:
      st.markdown(
          f"#### {donem_etiketi(aktif_donem)} — Yüklenen Evraklar"
      )
      st.dataframe(
          evrakli[["id", "gorev", "sorumlu", "son_guncelleyen", "son_ek_dosya"]],
          use_container_width=True,
          hide_index=True,
      )
    else:
      st.info(
          f"{donem_etiketi(aktif_donem)} döneminde kayıtlı evrak yolu yok."
      )

    st.markdown(f"#### {donem_etiketi(aktif_donem)} — İşlem Geçmişi")
    df_logs = get_log_df(secilen_firma, aktif_donem)
    if not df_logs.empty:
      st.dataframe(df_logs, use_container_width=True, hide_index=True)
    else:
      st.info(
          f"{donem_etiketi(aktif_donem)} döneminde bu firma için işlem kaydı"
          " yok."
      )
