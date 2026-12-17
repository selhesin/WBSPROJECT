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

st.set_page_config(page_title="WBSProject - Denetim & Veri Portalı", layout="wide")

DB_PATH = "denetim_sistemi.db"
UPLOAD_DIR = "yuklenen_evraklar"
os.makedirs(UPLOAD_DIR, exist_ok=True)

VARSAYILAN_FIRMALAR = [
    {"kod": "firma_a", "unvan": "Alfa Tam Tasdik A.Ş.", "donem": "2026-Q4"},
    {"kod": "firma_b", "unvan": "Beta İmalat ve Tic. Ltd.", "donem": "2026-11"},
    {"kod": "firma_c", "unvan": "Gamma Dış Ticaret A.Ş.", "donem": "2026-Q4"},
]

VARSAYILAN_KULLANICILAR = {
    "firma_a": {"sifre": "sifreA123", "firma_kod": "firma_a"},
    "firma_b": {"sifre": "sifreB456", "firma_kod": "firma_b"},
    "firma_c": {"sifre": "sifreC789", "firma_kod": "firma_c"},
}


def kullanicilari_getir() -> dict[str, dict[str, str]]:
    try:
        secret_users = st.secrets.get("USERS", {})
        if secret_users:
            sonuc = {}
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
            return sonuc
    except Exception:
        pass
    return VARSAYILAN_KULLANICILAR


def get_conn():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_conn()
    cur = conn.cursor()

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
            kullanici TEXT NOT NULL,
            hedef_id TEXT NOT NULL,
            islem TEXT NOT NULL,
            detay TEXT NOT NULL
        )
    """)

    conn.commit()

    for firma in VARSAYILAN_FIRMALAR:
        fkod = firma["kod"]
        donem = firma["donem"]
        mevcut = cur.execute(
            "SELECT COUNT(*) AS cnt FROM tasks WHERE firma_kod = ? AND donem = ?",
            (fkod, donem),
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
                        fkod,
                        donem,
                        str(r["id"]),
                        str(r["gorev"]),
                        int(r["sure"] if pd.notna(r["sure"]) else 0),
                        str(r.get("oncul", "") or ""),
                        int(r["ilerleme"] if "ilerleme" in r and pd.notna(r["ilerleme"]) else 0),
                        "Atanmadı",
                        "-",
                        "",
                        "",
                    ),
                )
    conn.commit()
    conn.close()


def log_ekle(firma_kod: str, kullanici: str, hedef_id: str, islem: str, detay: str):
    conn = get_conn()
    conn.execute(
        """
        INSERT INTO islem_gecmisi (zaman, firma_kod, kullanici, hedef_id, islem, detay)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            firma_kod,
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
            parca.add_header("Content-Disposition", f'attachment; filename="{guvenli_ad}"')
            msg.attach(parca)

        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
            server.login(gonderen, uygulama_sifresi)
            server.sendmail(gonderen, alici, msg.as_string())

        return True, f"E-posta gönderildi ({alici})."
    except Exception as e:
        return False, f"E-posta gönderim hatası: {e}"


def firma_unvan_bul(firma_kod: str) -> str:
    for f in VARSAYILAN_FIRMALAR:
        if f["kod"] == firma_kod:
            return f["unvan"]
    return firma_kod


def firma_donem_bul(firma_kod: str) -> str:
    for f in VARSAYILAN_FIRMALAR:
        if f["kod"] == firma_kod:
            return f["donem"]
    return "2026-Q4"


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
    conn = get_conn()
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


def get_bulgular_df(firma_kod: str | None = None) -> pd.DataFrame:
    conn = get_conn()
    if firma_kod:
        df = pd.read_sql_query(
            """
            SELECT * FROM bulgular
            WHERE firma_kod = ?
            ORDER BY id DESC
            """,
            conn,
            params=(firma_kod,),
        )
    else:
        df = pd.read_sql_query(
            "SELECT * FROM bulgular ORDER BY id DESC",
            conn,
        )
    conn.close()
    return df


def get_log_df(firma_kod: str | None = None) -> pd.DataFrame:
    conn = get_conn()
    if firma_kod:
        df = pd.read_sql_query(
            """
            SELECT zaman AS Zaman, firma_kod AS Firma, kullanici AS Kullanıcı,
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
            SELECT zaman AS Zaman, firma_kod AS Firma, kullanici AS Kullanıcı,
                   hedef_id AS Kayıt, islem AS İşlem, detay AS Detay
            FROM islem_gecmisi
            ORDER BY id DESC
            """,
            conn,
        )
    conn.close()
    return df


init_db()

# --- Oturum Durumu ---
if "oturum_rol" not in st.session_state:
    st.session_state.oturum_rol = None  # None | "admin" | "firma"
if "oturum_kullanici" not in st.session_state:
    st.session_state.oturum_kullanici = None
if "aktif_firma" not in st.session_state:
    st.session_state.aktif_firma = "firma_a"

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


# --- Sol Menü ---
with st.sidebar:
    st.title("WBSProject Denetim")
    st.caption(f"Kullanıcı: `{st.session_state.oturum_kullanici}`")

    if st.session_state.oturum_rol == "admin":
        firma_kodlari = [f["kod"] for f in VARSAYILAN_FIRMALAR]
        secilen_firma = st.selectbox(
            "Aktif Firma / Mükellef",
            options=firma_kodlari,
            index=firma_kodlari.index(st.session_state.aktif_firma)
            if st.session_state.aktif_firma in firma_kodlari
            else 0,
            format_func=lambda k: f"{k} — {firma_unvan_bul(k)}",
        )
        st.session_state.aktif_firma = secilen_firma
        aktif_donem = firma_donem_bul(secilen_firma)
        st.caption(f"Aktif Dönem: **{aktif_donem}**")
        baslangic_tarihi = st.date_input("Proje Başlangıç Tarihi", value=date(2027, 1, 4))
    else:
        secilen_firma = st.session_state.aktif_firma
        aktif_donem = firma_donem_bul(secilen_firma)
        st.caption(f"Firma: **{firma_unvan_bul(secilen_firma)}**")
        st.caption(f"Dönem: **{aktif_donem}**")
        baslangic_tarihi = date(2027, 1, 4)

    st.divider()
    if st.button("Çıkış Yap"):
        st.session_state.oturum_rol = None
        st.session_state.oturum_kullanici = None
        st.rerun()


# =========================================================
# 1. FİRMA EKRANI (SADECE KENDİ VERİ YÜKLEME + BULGULARI)
# =========================================================
if st.session_state.oturum_rol == "firma":
    unvan = firma_unvan_bul(secilen_firma)
    st.title(f"{unvan} — Veri Yükleme & Bulgu Ekranı")
    st.caption(f"Firma Kodu: `{secilen_firma}` | Dönem: `{aktif_donem}`")

    df_tasks = get_tasks_df(secilen_firma, aktif_donem)
    df_firma_bulgu = get_bulgular_df(secilen_firma)

    acik_bulgu_sayisi = 0
    if not df_firma_bulgu.empty:
        acik_bulgu_sayisi = int((df_firma_bulgu["durum"] != "Kapandı").sum())

    m1, m2, m3 = st.columns(3)
    m1.metric("Denetim Adımı", len(df_tasks))
    m2.metric("Ort. İlerleme", f"%{df_tasks['ilerleme'].mean():.1f}" if not df_tasks.empty else "%0.0")
    m3.metric("Açık / Bekleyen Bulgu", acik_bulgu_sayisi)

    sekme_bulgu, sekme_gorev = st.tabs([
        f"Denetçi Bulguları ({len(df_firma_bulgu)})",
        f"Veri & Evrak Yükleme ({len(df_tasks)})",
    ])

    with sekme_bulgu:
        st.subheader("Denetçiden Firmanıza Düşen Bulgular")
        if df_firma_bulgu.empty:
            st.info("Bu firma için henüz açılmış bir denetim bulgusu bulunmuyor.")
        else:
            for _, b_row in df_firma_bulgu.iterrows():
                bid = int(b_row["id"])
                durum_rozet = "✅" if b_row["durum"] == "Kapandı" else "⚠️"
                kart_baslik = (
                    f"{durum_rozet} Bulgu #{bid} — {b_row['baslik']} "
                    f"[{b_row['oncelik']} | {b_row['durum']} | {b_row['ilgili_adim']}]"
                )
                with st.expander(kart_baslik, expanded=(b_row["durum"] != "Kapandı")):
                    st.write(f"**Dönem:** {b_row['donem']} | **Oluşturulma:** {b_row['olusturma_zamani']}")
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
                            options=["Açık", "Mükellef Cevabı Bekleniyor", "İncelenmek Üzere Cevaplandı"],
                            index=2 if b_row["durum"] == "İncelenmek Üzere Cevaplandı" else 1,
                        )
                        ek_evrak = st.file_uploader(
                            "Açıklamaya Ek Evrak Yükle",
                            type=["pdf", "xlsx", "xls", "csv", "png", "jpg", "jpeg"],
                            key=f"bulgu_uploader_{bid}",
                        )
                        mail_bildir = st.checkbox("Yanıtı denetçiye e-posta ile bildir", value=True, key=f"b_mail_{bid}")
                        gonder_btn = st.form_submit_button("Yanıtı Kaydet")

                        if gonder_btn:
                            kaydedilen_yol = str(b_row["firma_ek_dosya"] or "")
                            dosya_adi = None
                            dosya_bayt = None
                            if ek_evrak is not None:
                                kaydedilen_yol = dosya_kaydet(secilen_firma, aktif_donem, ek_evrak)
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
                                f"Durum: {yeni_durum}" + (f" | Ek: {dosya_adi}" if dosya_adi else ""),
                            )
                            st.success(f"Bulgu #{bid} için yanıtınız kaydedildi.")

                            if mail_bildir:
                                konu = f"[Denetim Bulgu Yanıtı] {unvan} - Bulgu #{bid}: {b_row['baslik']}"
                                icerik = (
                                    f"Firma: {unvan} ({secilen_firma})\n"
                                    f"Dönem: {aktif_donem}\n"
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
        st.subheader("Dönem Veri ve Evrak Yükleme")
        conn = get_conn()
        task_rows = conn.execute(
            "SELECT * FROM tasks WHERE firma_kod = ? AND donem = ? ORDER BY id ASC",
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

            ikon = "✅" if m_ilerleme == 100 else ("🔄" if m_ilerleme > 0 else "⏳")
            with st.expander(f"{ikon} {tid} — {g_adi} (%{m_ilerleme}) | Sorumlu: {m_sorumlu}", expanded=False):
                with st.form(key=f"task_form_{pk_id}"):
                    c1, c2, c3 = st.columns([2, 1, 1])
                    with c1:
                        y_sorumlu = st.text_input("Sorumlu", value=m_sorumlu)
                    with c2:
                        y_sure = st.number_input("Süre (Gün)", min_value=0, value=m_sure, step=1)
                    with c3:
                        y_ilerleme = st.slider("İlerleme (%)", min_value=0, max_value=100, value=m_ilerleme, step=5)

                    y_not = st.text_area("Not / Açıklama", value=m_not, height=70)
                    y_dosya = st.file_uploader(
                        "Veri / Evrak Dosyası Yükle (Mizan, Excel, PDF, CSV, XML, Görsel)",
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
                            (y_sorumlu, int(y_sure), int(y_ilerleme), y_not, unvan, kayit_yolu, pk_id),
                        )
                        conn.commit()
                        conn.close()

                        detay = f"İlerleme: %{y_ilerleme} | Süre: {int(y_sure)}g"
                        if dosya_adi:
                            detay += f" | Dosya: {dosya_adi}"
                        log_ekle(secilen_firma, unvan, tid, "Görev / Evrak Güncelleme", detay)
                        st.success(f"{tid} kaydedildi.")

                        if mail_at:
                            konu = f"[Denetim Veri/Görev] {unvan} ({aktif_donem}) - {tid}: %{y_ilerleme}"
                            icerik = (
                                f"Firma: {unvan} ({secilen_firma})\n"
                                f"Dönem: {aktif_donem}\n"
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
# 2. YÖNETİCİ / DENETÇİ PANELİ (3 AYRI SEKME)
# =========================================================
else:
    st.title("Denetçi Paneli — Yönetim ve Denetim Masası")
    sec_unvan = firma_unvan_bul(secilen_firma)
    sec_donem = firma_donem_bul(secilen_firma)

    panel1, panel2, panel3 = st.tabs([
        "1. Firma Kartları & Bulgular",
        "2. Kritik Yol (CPM) & Gantt",
        "3. Evraklar & İşlem Geçmişi",
    ])

    with panel1:
        st.subheader("Firma Kartları (Gelen Veriler & Açık Bulgular)")
        tum_bulgular = get_bulgular_df()
        kart_sutunlar = st.columns(len(VARSAYILAN_FIRMALAR))

        for idx, f_info in enumerate(VARSAYILAN_FIRMALAR):
            fk = f_info["kod"]
            fu = f_info["unvan"]
            fd = f_info["donem"]
            f_tasks = get_tasks_df(fk, fd)
            f_bulgular = tum_bulgular[tum_bulgular["firma_kod"] == fk] if not tum_bulgular.empty else pd.DataFrame()
            acik_say = int((f_bulgular["durum"] != "Kapandı").sum()) if not f_bulgular.empty else 0
            dosyali_adim = int((f_tasks["son_ek_dosya"].fillna("") != "").sum()) if not f_tasks.empty else 0
            ort_il = float(f_tasks["ilerleme"].mean()) if not f_tasks.empty else 0.0

            with kart_sutunlar[idx]:
                with st.container(border=True):
                    st.markdown(f"### {fu}")
                    st.caption(f"Kod: `{fk}` | Dönem: `{fd}`")
                    st.metric("Açık Bulgu", acik_say)
                    st.write(f"**İlerleme:** %{ort_il:.1f} | **Dosyalı Adım:** {dosyali_adim}/{len(f_tasks)}")
                    if st.button("Bu Firmayı İncele", key=f"sec_firma_{fk}"):
                        st.session_state.aktif_firma = fk
                        st.rerun()

        st.divider()
        st.subheader(f"Denetim Bulguları — {sec_unvan} ({sec_donem})")
        col_yeni, col_liste = st.columns([1, 1.4])

        with col_yeni:
            st.markdown("#### Yeni Bulgu Yaz (Firmanın Paneline Düşer)")
            with st.form("yeni_bulgu_form"):
                b_baslik = st.text_input("Bulgu Başlığı (örn: 191 İndirilecek KDV Mutabakat Farkı)")
                b_adim = st.text_input("İlgili Dönem / Denetim Adımı", value=f"{sec_donem} - KDV / Mizan Kontrolü")
                b_oncelik = st.selectbox("Öncelik", ["Yüksek", "Orta", "Düşük"])
                b_durum = st.selectbox("Başlangıç Durumu", ["Açık", "Mükellef Cevabı Bekleniyor"])
                b_aciklama = st.text_area("Bulgu Detayı ve İstenen Açıklama / Evrak", height=110)
                b_mail = st.checkbox("Bulguyu e-posta ile de kaydet/gönder", value=False)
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
                                sec_donem,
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
                            "Denetçi",
                            b_baslik.strip(),
                            "Yeni Bulgu",
                            f"Öncelik: {b_oncelik} | Durum: {b_durum}",
                        )
                        st.success("Bulgu kaydedildi ve ilgili firmanın paneline düştü.")

                        if b_mail:
                            konu = f"[Yeni Denetim Bulgusu] {sec_unvan} - {b_baslik.strip()}"
                            icerik = (
                                f"Firma: {sec_unvan} ({secilen_firma})\n"
                                f"Dönem: {sec_donem}\n"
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
            st.markdown("#### Firmaya Açılan Bulgular ve Yanıtları")
            f_bulgu_df = get_bulgular_df(secilen_firma)
            if f_bulgu_df.empty:
                st.info("Bu firmada henüz bulgu yok.")
            else:
                for _, brow in f_bulgu_df.iterrows():
                    bid = int(brow["id"])
                    with st.expander(f"#{bid} — {brow['baslik']} [{brow['durum']} | {brow['oncelik']}]", expanded=True):
                        st.write(f"**Adım:** {brow['ilgili_adim']} | **Güncelleme:** {brow['guncelleme_zamani']}")
                        st.write(f"**Bulgu:** {brow['aciklama']}")
                        st.write(f"**Firma Yanıtı:** {brow['firma_yaniti'] or '_Henüz yanıt verilmedi_'}")
                        if brow["firma_ek_dosya"]:
                            st.caption(f"Firma Ek Dosyası: `{brow['firma_ek_dosya']}`")

                        durum_secenekleri = ["Açık", "Mükellef Cevabı Bekleniyor", "İncelenmek Üzere Cevaplandı", "Kapandı"]
                        mevcut_idx = durum_secenekleri.index(brow["durum"]) if brow["durum"] in durum_secenekleri else 0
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
                                "UPDATE bulgular SET durum = ?, guncelleme_zamani = ? WHERE id = ?",
                                (yeni_d, simdi, bid),
                            )
                            conn.commit()
                            conn.close()
                            log_ekle(secilen_firma, "Denetçi", f"BULGU-#{bid}", "Durum Güncelleme", f"Yeni durum: {yeni_d}")
                            st.rerun()

    with panel2:
        st.subheader(f"Kritik Yol (CPM) ve Gantt — {sec_unvan} ({sec_donem})")
        df_t = get_tasks_df(secilen_firma, sec_donem)
        if not df_t.empty:
            try:
                df_cpm = cpm_hesapla(df_t[["id", "gorev", "sure", "oncul", "ilerleme"]])
                df_cpm = df_cpm.merge(
                    df_t[["id", "sorumlu", "son_guncelleyen", "not_alani", "son_ek_dosya"]],
                    on="id",
                    how="left",
                )
                toplam_gun = int(df_cpm["EF"].max())
                kritik_zincir = " -> ".join(df_cpm.loc[df_cpm["Kritik"] == "EVET", "id"].tolist())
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
                    hover_data=["id", "sorumlu", "sure", "oncul", "ES", "EF", "Esneklik", "ilerleme", "son_ek_dosya"],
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
        st.subheader(f"Evrak Arşivi ve İşlem Geçmişi — {sec_unvan} ({sec_donem})")
        df_t_evrak = get_tasks_df(secilen_firma, sec_donem)
        evrakli = df_t_evrak[df_t_evrak["son_ek_dosya"].fillna("") != ""] if not df_t_evrak.empty else pd.DataFrame()
        if not evrakli.empty:
            st.markdown("#### Görev Kartlarından Yüklenen Evraklar")
            st.dataframe(
                evrakli[["id", "gorev", "sorumlu", "son_guncelleyen", "son_ek_dosya"]],
                use_container_width=True,
                hide_index=True,
            )
        else:
            st.info("Görev kartlarında henüz kayıtlı evrak yolu yok.")

        st.markdown("#### İşlem Geçmişi (Audit Trail)")
        df_logs = get_log_df(secilen_firma)
        if not df_logs.empty:
            st.dataframe(df_logs, use_container_width=True, hide_index=True)
        else:
            st.info("Bu firma için henüz işlem kaydı yok.")
