from datetime import date, datetime
import os
import smtplib
from email.mime.base import MIMEBase
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email import encoders

import pandas as pd
import plotly.express as px
import streamlit as st
from cpm_engine import cpm_hesapla, varsayilan_gorevler

st.set_page_config(page_title="WBSProject - Görev & CPM Yönetimi", layout="wide")


def gmail_gonder(
    konu: str,
    icerik: str,
    ek_dosya_adi: str | None = None,
    ek_dosya_icerik: bytes | None = None,
) -> tuple[bool, str]:
    """Streamlit secrets üzerinden Gmail SMTP ile (isteğe bağlı ekli) e-posta gönderir."""
    try:
        gonderen = st.secrets["EMAIL_SENDER"]
        uygulama_sifresi = st.secrets["EMAIL_PASSWORD"]
        alici = st.secrets["EMAIL_RECEIVER"]
    except Exception:
        return False, "Gmail ayarları (st.secrets) henüz tanımlanmamış."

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
                "Content-Disposition",
                f'attachment; filename="{guvenli_ad}"',
            )
            msg.attach(parca)

        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
            server.login(gonderen, uygulama_sifresi)
            server.sendmail(gonderen, alici, msg.as_string())

        if ek_dosya_adi:
            return True, f"E-posta ve '{ek_dosya_adi}' eki başarıyla gönderildi ({alici})."
        return True, f"E-posta başarıyla gönderildi ({alici})."
    except Exception as e:
        return False, f"E-posta gönderim hatası: {e}"


# --- Oturum Durumu (Session State) ---
if "gorev_df" not in st.session_state:
    df_init = varsayilan_gorevler()
    if "not" not in df_init.columns:
        df_init["not"] = ""
    if "sorumlu" not in df_init.columns:
        df_init["sorumlu"] = "Atanmadı"
    if "son_ek_dosya" not in df_init.columns:
        df_init["son_ek_dosya"] = ""
    st.session_state.gorev_df = df_init

if "loglar" not in st.session_state:
    st.session_state.loglar = []

# --- Sol Menü (Ekran Seçimi) ---
with st.sidebar:
    st.title("WBSProject")
    gorunum = st.radio(
        "Ekran Seçin",
        ["Çalışan Ekranı (Görev Kartları)", "Yönetici Ekranı (Rapor & CPM)"],
    )
    st.divider()
    baslangic_tarihi = st.date_input("Proje Başlangıç Tarihi", value=date(2027, 1, 4))

    if st.button("Varsayılan Görevlere Dön"):
        df_init = varsayilan_gorevler()
        df_init["not"] = ""
        df_init["sorumlu"] = "Atanmadı"
        df_init["son_ek_dosya"] = ""
        st.session_state.gorev_df = df_init
        st.session_state.loglar = []
        st.rerun()

# Her iki ekran için CPM hesabını canlı çalıştır
try:
    df_sonuc = cpm_hesapla(st.session_state.gorev_df)
    ek_bilgi = st.session_state.gorev_df[["id", "sorumlu", "not", "son_ek_dosya"]]
    df_sonuc = df_sonuc.merge(ek_bilgi, on="id", how="left")
except ValueError as hata:
    st.error(f"Planlama Hatası: {hata}")
    df_sonuc = pd.DataFrame()


# =========================================================
# 1. ÇALIŞAN EKRANI (GÖREV KARTLARI)
# =========================================================
if gorunum == "Çalışan Ekranı (Görev Kartları)":
    st.title("Çalışan Ekranı — Görev Kartları")
    st.caption("İlerleme, süre, not ve kanıt/çıktı dosyasını kart üzerinden güncelle. Seçersen yönetici mailine düşer.")

    for idx, row in st.session_state.gorev_df.iterrows():
        tid = str(row["id"])
        gorev_adi = str(row["gorev"])
        mevcut_ilerleme = int(row["ilerleme"])
        mevcut_sure = int(row["sure"])
        mevcut_sorumlu = str(row.get("sorumlu", "Atanmadı"))
        mevcut_not = str(row.get("not", ""))
        mevcut_ek = str(row.get("son_ek_dosya", ""))

        kritik_etiket = ""
        if not df_sonuc.empty:
            k_durum = df_sonuc.loc[df_sonuc["id"] == tid, "Kritik"].values[0]
            if k_durum == "EVET":
                kritik_etiket = " [KRİTİK]"

        durum_ikonu = "✅" if mevcut_ilerleme == 100 else ("🔄" if mevcut_ilerleme > 0 else "⏳")

        with st.expander(f"{durum_ikonu} {tid} — {gorev_adi} (%{mevcut_ilerleme}){kritik_etiket}", expanded=False):
            with st.form(key=f"form_{tid}"):
                col1, col2, col3 = st.columns([2, 1, 1])
                with col1:
                    yeni_sorumlu = st.text_input("Sorumlu", value=mevcut_sorumlu)
                with col2:
                    yeni_sure = st.number_input("Süre (Gün)", min_value=0, value=mevcut_sure, step=1)
                with col3:
                    yeni_ilerleme = st.slider("İlerleme (%)", min_value=0, max_value=100, value=mevcut_ilerleme, step=5)

                yeni_not = st.text_area("Günlük Not / Gecikme Sebebi", value=mevcut_not, height=80)
                yuklenen_dosya = st.file_uploader(
                    "Kanıt / Çıktı Dosyası Yükle (PDF, Excel, CSV, Görsel)",
                    type=["pdf", "xlsx", "xls", "csv", "png", "jpg", "jpeg"],
                    key=f"uploader_{tid}",
                )
                if mevcut_ek and yuklenen_dosya is None:
                    st.caption(f"Son eklenen dosya: `{mevcut_ek}`")

                mail_at = st.checkbox(
                    "Bu güncellemeyi (ve varsa dosyayı) yöneticiye e-posta ile bildir",
                    value=(yuklenen_dosya is not None or yeni_ilerleme == 100 or yeni_sure > mevcut_sure),
                )

                kaydet = st.form_submit_button("Güncelle ve Kaydet")

                if kaydet:
                    dosya_adi = yuklenen_dosya.name if yuklenen_dosya is not None else None
                    dosya_bayt = yuklenen_dosya.getvalue() if yuklenen_dosya is not None else None

                    st.session_state.gorev_df.at[idx, "sorumlu"] = yeni_sorumlu
                    st.session_state.gorev_df.at[idx, "sure"] = yeni_sure
                    st.session_state.gorev_df.at[idx, "ilerleme"] = yeni_ilerleme
                    st.session_state.gorev_df.at[idx, "not"] = yeni_not
                    if dosya_adi:
                        st.session_state.gorev_df.at[idx, "son_ek_dosya"] = dosya_adi

                    zaman = datetime.now().strftime("%Y-%m-%d %H:%M")
                    ek_bilgi_metin = f" | Ek: {dosya_adi}" if dosya_adi else ""
                    log_mesaj = (
                        f"{zaman} | {tid} ({gorev_adi}) -> %{yeni_ilerleme}, "
                        f"Süre: {yeni_sure} gün | Sorumlu: {yeni_sorumlu}{ek_bilgi_metin}"
                    )
                    st.session_state.loglar.insert(0, log_mesaj)

                    st.success(f"{tid} başarıyla güncellendi!")

                    if mail_at:
                        konu = f"[WBSProject] {tid} Güncellendi: %{yeni_ilerleme}"
                        if dosya_adi:
                            konu += f" (Ek: {dosya_adi})"
                        icerik = (
                            f"Merhaba,\n\n"
                            f"{tid} - {gorev_adi} görev kartında güncelleme yapıldı:\n"
                            f"- Sorumlu: {yeni_sorumlu}\n"
                            f"- İlerleme: %{mevcut_ilerleme} -> %{yeni_ilerleme}\n"
                            f"- Süre: {mevcut_sure} gün -> {yeni_sure} gün\n"
                            f"- Yüklenen Dosya: {dosya_adi or 'Yok'}\n"
                            f"- Not: {yeni_not or '-'}\n"
                            f"- Zaman: {zaman}\n"
                        )
                        basarili, mesaj = gmail_gonder(konu, icerik, dosya_adi, dosya_bayt)
                        if basarili:
                            st.info(mesaj)
                        else:
                            st.warning(mesaj)
                    st.rerun()

    st.divider()
    with st.expander("➕ Yeni Görev (WBS Kalemi) Ekle"):
        with st.form("yeni_gorev_form"):
            c1, c2, c3, c4 = st.columns([1, 2, 1, 1])
            with c1:
                e_id = st.text_input("Görev ID (örn: G6)")
            with c2:
                e_ad = st.text_input("Görev Adı")
            with c3:
                e_sure = st.number_input("Süre (Gün)", min_value=0, value=2, step=1)
            with c4:
                e_oncul = st.text_input("Öncül (örn: G5)")
            e_sorumlu = st.text_input("Sorumlu Kişi", value="Atanmadı")
            if st.form_submit_button("Listeye Ekle"):
                if e_id.strip() and e_ad.strip():
                    yeni_satir = pd.DataFrame([{
                        "id": e_id.strip(),
                        "gorev": e_ad.strip(),
                        "sure": int(e_sure),
                        "oncul": e_oncul.strip(),
                        "ilerleme": 0,
                        "sorumlu": e_sorumlu.strip(),
                        "not": "",
                        "son_ek_dosya": "",
                    }])
                    st.session_state.gorev_df = pd.concat([st.session_state.gorev_df, yeni_satir], ignore_index=True)
                    st.success(f"{e_id} eklendi!")
                    st.rerun()
                else:
                    st.error("Görev ID ve Görev Adı boş bırakılamaz.")


# =========================================================
# 2. YÖNETİCİ EKRANI (RAPOR & CPM)
# =========================================================
else:
    st.title("Yönetici Ekranı — Proje Özeti ve Kritik Yol (CPM)")
    if df_sonuc.empty:
        st.stop()

    toplam_gun = int(df_sonuc["EF"].max())
    kritik_zincir = " -> ".join(df_sonuc.loc[df_sonuc["Kritik"] == "EVET", "id"].tolist())
    kritik_adet = int((df_sonuc["Kritik"] == "EVET").sum())
    ort_ilerleme = float(df_sonuc["ilerleme"].mean())

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Toplam Süre", f"{toplam_gun} Gün")
    k2.metric("Kritik Görev", f"{kritik_adet} / {len(df_sonuc)}")
    k3.metric("Ortalama İlerleme", f"%{ort_ilerleme:.1f}")
    k4.metric("Kritik Yol", kritik_zincir if kritik_zincir else "-")

    st.subheader("Gantt Zaman Çizelgesi")
    ts_baslangic = pd.Timestamp(baslangic_tarihi)
    fig = px.timeline(
        df_sonuc,
        x_start=ts_baslangic + pd.to_timedelta(df_sonuc["ES"], unit="D"),
        x_end=ts_baslangic + pd.to_timedelta(df_sonuc["EF"], unit="D"),
        y="gorev",
        color="Kritik",
        color_discrete_map={"EVET": "#d93025", "HAYIR": "#1a73e8"},
        hover_data=["id", "sorumlu", "sure", "oncul", "ES", "EF", "Esneklik", "ilerleme", "son_ek_dosya"],
    )
    fig.update_yaxes(autorange="reversed")
    fig.update_layout(height=360, margin=dict(l=10, r=10, t=30, b=10))
    st.plotly_chart(fig, use_container_width=True)

    st.subheader("Detaylı CPM Tablosu")
    st.dataframe(df_sonuc, use_container_width=True, hide_index=True)

    col_a, col_b = st.columns(2)
    with col_a:
        csv_cikti = df_sonuc.to_csv(index=False).encode("utf-8-sig")
        st.download_button(
            label="CPM Raporunu CSV İndir",
            data=csv_cikti,
            file_name="wbsproject_yonetici_raporu.csv",
            mime="text/csv",
        )
    with col_b:
        if st.button("Güncel Özeti Yönetici Mailine Gönder"):
            konu = f"[WBSProject] Proje Durum Özeti — Ort. İlerleme %{ort_ilerleme:.1f}"
            satir_metni = "\n".join([
                f"- {r['id']} {r['gorev']} | %{r['ilerleme']:.0f} | Süre: {r['sure']}g | Kritik: {r['Kritik']} | Sorumlu: {r['sorumlu']} | Ek: {r['son_ek_dosya'] or '-'}"
                for _, r in df_sonuc.iterrows()
            ])
            icerik = (
                f"WBSProject Güncel Yönetici Özeti\n\n"
                f"Toplam Süre: {toplam_gun} Gün\n"
                f"Kritik Yol: {kritik_zincir}\n"
                f"Ortalama İlerleme: %{ort_ilerleme:.1f}\n\n"
                f"Görevler:\n{satir_metni}\n"
            )
            basarili, mesaj = gmail_gonder(konu, icerik)
            if basarili:
                st.success(mesaj)
            else:
                st.warning(mesaj)

    if st.session_state.loglar:
        st.subheader("Son Güncelleme Kayıtları")
        for l in st.session_state.loglar[:10]:
            st.text(l)
