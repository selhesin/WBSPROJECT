from datetime import date, datetime
import os
import smtplib
from email import encoders
from email.mime.base import MIMEBase
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import pandas as pd
import plotly.express as px
import streamlit as st
from cpm_engine import cpm_hesapla, varsayilan_gorevler

st.set_page_config(page_title="WBSProject - Görev & CPM Yönetimi", layout="wide")

# Ekip üyelerini buradan kendi isimlerinizle değiştirebilirsiniz
EKIP_KULLANICILARI = [
    "Kullanıcı 1",
    "Kullanıcı 2",
    "Kullanıcı 3",
    "Kullanıcı 4",
]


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
            return True, f"E-posta ve '{ek_dosya_adi}' eki gönderildi ({alici})."
        return True, f"E-posta gönderildi ({alici})."
    except Exception as e:
        return False, f"E-posta gönderim hatası: {e}"


def gecmis_ekle(kullanici: str, gorev_id: str, gorev_adi: str, islem: str, detay: str):
    """İşlem geçmişine yeni kayıt ekler."""
    st.session_state.islem_gecmisi.insert(
        0,
        {
            "Zaman": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "Kullanıcı": kullanici,
            "Görev ID": gorev_id,
            "Görev": gorev_adi,
            "İşlem": islem,
            "Detay": detay,
        },
    )


# --- Oturum Durumu (Session State) ---
if "gorev_df" not in st.session_state:
    df_init = varsayilan_gorevler()
    df_init["sorumlu"] = "Atanmadı"
    df_init["son_guncelleyen"] = "-"
    df_init["not"] = ""
    df_init["son_ek_dosya"] = ""
    st.session_state.gorev_df = df_init

if "islem_gecmisi" not in st.session_state:
    st.session_state.islem_gecmisi = []

if "yonetici_giris_yapildi" not in st.session_state:
    st.session_state.yonetici_giris_yapildi = False

# --- Sol Menü ---
with st.sidebar:
    st.title("WBSProject")

    aktif_kullanici = st.selectbox("Aktif Kullanıcı Profili", EKIP_KULLANICILARI)
    gorunum = st.radio(
        "Ekran Seçin",
        ["Çalışan Ekranı (Görev Kartları)", "Yönetici Ekranı (Rapor & CPM)"],
    )

    st.divider()
    baslangic_tarihi = st.date_input("Proje Başlangıç Tarihi", value=date(2027, 1, 4))

    if st.session_state.yonetici_giris_yapildi:
        if st.button("Yönetici Panelini Kilitle"):
            st.session_state.yonetici_giris_yapildi = False
            st.rerun()

    if st.button("Varsayılan Görevlere Dön"):
        df_init = varsayilan_gorevler()
        df_init["sorumlu"] = "Atanmadı"
        df_init["son_guncelleyen"] = "-"
        df_init["not"] = ""
        df_init["son_ek_dosya"] = ""
        st.session_state.gorev_df = df_init
        st.session_state.islem_gecmisi = []
        st.rerun()

# Her iki ekran için CPM hesabını canlı çalıştır
try:
    df_sonuc = cpm_hesapla(st.session_state.gorev_df)
    ek_bilgi = st.session_state.gorev_df[["id", "sorumlu", "son_guncelleyen", "not", "son_ek_dosya"]]
    df_sonuc = df_sonuc.merge(ek_bilgi, on="id", how="left")
except ValueError as hata:
    st.error(f"Planlama Hatası: {hata}")
    df_sonuc = pd.DataFrame()


# =========================================================
# 1. ÇALIŞAN EKRANI (GÖREV KARTLARI)
# =========================================================
if gorunum == "Çalışan Ekranı (Görev Kartları)":
    st.title("Çalışan Ekranı — Görev Kartları")
    st.caption(f"Aktif profil: **{aktif_kullanici}** — Yaptığın her değişiklik ve eklediğin dosya adınla kaydedilir.")

    for idx, row in st.session_state.gorev_df.iterrows():
        tid = str(row["id"])
        gorev_adi = str(row["gorev"])
        mevcut_ilerleme = int(row["ilerleme"])
        mevcut_sure = int(row["sure"])
        mevcut_sorumlu = str(row.get("sorumlu", "Atanmadı"))
        mevcut_guncelleyen = str(row.get("son_guncelleyen", "-"))
        mevcut_not = str(row.get("not", ""))
        mevcut_ek = str(row.get("son_ek_dosya", ""))

        kritik_etiket = ""
        if not df_sonuc.empty:
            k_durum = df_sonuc.loc[df_sonuc["id"] == tid, "Kritik"].values[0]
            if k_durum == "EVET":
                kritik_etiket = " [KRİTİK]"

        durum_ikonu = "✅" if mevcut_ilerleme == 100 else ("🔄" if mevcut_ilerleme > 0 else "⏳")
        baslik = f"{durum_ikonu} {tid} — {gorev_adi} (%{mevcut_ilerleme}){kritik_etiket} | Son: {mevcut_guncelleyen}"

        with st.expander(baslik, expanded=False):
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

                    degisiklikler = []
                    if yeni_ilerleme != mevcut_ilerleme:
                        degisiklikler.append(f"İlerleme: %{mevcut_ilerleme} -> %{yeni_ilerleme}")
                    if yeni_sure != mevcut_sure:
                        degisiklikler.append(f"Süre: {mevcut_sure}g -> {yeni_sure}g")
                    if yeni_sorumlu != mevcut_sorumlu:
                        degisiklikler.append(f"Sorumlu: {mevcut_sorumlu} -> {yeni_sorumlu}")
                    if yeni_not != mevcut_not:
                        degisiklikler.append("Not güncellendi")
                    if dosya_adi:
                        degisiklikler.append(f"Ek dosya: {dosya_adi}")

                    detay_metin = " | ".join(degisiklikler) if degisiklikler else "Değişiklik olmadan yeniden kaydedildi"

                    st.session_state.gorev_df.at[idx, "sorumlu"] = yeni_sorumlu
                    st.session_state.gorev_df.at[idx, "sure"] = yeni_sure
                    st.session_state.gorev_df.at[idx, "ilerleme"] = yeni_ilerleme
                    st.session_state.gorev_df.at[idx, "not"] = yeni_not
                    st.session_state.gorev_df.at[idx, "son_guncelleyen"] = aktif_kullanici
                    if dosya_adi:
                        st.session_state.gorev_df.at[idx, "son_ek_dosya"] = dosya_adi

                    gecmis_ekle(aktif_kullanici, tid, gorev_adi, "Güncelleme", detay_metin)
                    st.success(f"{tid} ({aktif_kullanici}) tarafından güncellendi!")

                    if mail_at:
                        konu = f"[WBSProject] {tid} Güncellendi ({aktif_kullanici}): %{yeni_ilerleme}"
                        if dosya_adi:
                            konu += f" (Ek: {dosya_adi})"
                        icerik = (
                            f"Merhaba,\n\n"
                            f"{tid} - {gorev_adi} görev kartında güncelleme yapıldı:\n"
                            f"- Güncelleyen: {aktif_kullanici}\n"
                            f"- Sorumlu: {yeni_sorumlu}\n"
                            f"- Değişiklikler: {detay_metin}\n"
                            f"- Not: {yeni_not or '-'}\n"
                            f"- Zaman: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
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
            e_sorumlu = st.text_input("Sorumlu Kişi", value=aktif_kullanici)
            if st.form_submit_button("Listeye Ekle"):
                if e_id.strip() and e_ad.strip():
                    yeni_satir = pd.DataFrame([{
                        "id": e_id.strip(),
                        "gorev": e_ad.strip(),
                        "sure": int(e_sure),
                        "oncul": e_oncul.strip(),
                        "ilerleme": 0,
                        "sorumlu": e_sorumlu.strip(),
                        "son_guncelleyen": aktif_kullanici,
                        "not": "",
                        "son_ek_dosya": "",
                    }])
                    st.session_state.gorev_df = pd.concat([st.session_state.gorev_df, yeni_satir], ignore_index=True)
                    gecmis_ekle(
                        aktif_kullanici,
                        e_id.strip(),
                        e_ad.strip(),
                        "Yeni Görev",
                        f"Süre: {int(e_sure)}g | Öncül: {e_oncul.strip() or '-'} | Sorumlu: {e_sorumlu.strip()}",
                    )
                    st.success(f"{e_id} eklendi!")
                    st.rerun()
                else:
                    st.error("Görev ID ve Görev Adı boş bırakılamaz.")

    if st.session_state.islem_gecmisi:
        st.subheader("Son İşlem Geçmişi")
        st.dataframe(pd.DataFrame(st.session_state.islem_gecmisi[:8]), use_container_width=True, hide_index=True)


# =========================================================
# 2. YÖNETİCİ EKRANI (ŞİFRELİ RAPOR & CPM)
# =========================================================
else:
    st.title("Yönetici Ekranı — Proje Özeti ve Kritik Yol (CPM)")

    yonetici_sifresi = str(st.secrets.get("ADMIN_PASSWORD", "1234"))
    if not st.session_state.yonetici_giris_yapildi:
        st.warning("Yönetici rapor ekranına erişmek için şifre girin.")
        girilen_sifre = st.text_input("Yönetici Şifresi", type="password", key="admin_pass_input")
        if st.button("Yönetici Panelini Aç"):
            if girilen_sifre == yonetici_sifresi:
                st.session_state.yonetici_giris_yapildi = True
                st.rerun()
            else:
                st.error("Hatalı yönetici şifresi.")
        st.stop()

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
        hover_data=["id", "sorumlu", "son_guncelleyen", "sure", "oncul", "ES", "EF", "Esneklik", "ilerleme", "son_ek_dosya"],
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
                f"- {r['id']} {r['gorev']} | %{r['ilerleme']:.0f} | Süre: {r['sure']}g | Kritik: {r['Kritik']} | Sorumlu: {r['sorumlu']} | Son: {r['son_guncelleyen']}"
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

    st.divider()
    st.subheader("İşlem Geçmişi (Kim, Ne Zaman, Neyi Değiştirdi?)")
    if st.session_state.islem_gecmisi:
        df_gecmis = pd.DataFrame(st.session_state.islem_gecmisi)
        st.dataframe(df_gecmis, use_container_width=True, hide_index=True)
        gecmis_csv = df_gecmis.to_csv(index=False).encode("utf-8-sig")
        st.download_button(
            label="İşlem Geçmişini CSV İndir",
            data=gecmis_csv,
            file_name="wbsproject_islem_gecmisi.csv",
            mime="text/csv",
        )
    else:
        st.info("Henüz kaydedilmiş bir güncelleme veya değişiklik yok.")
