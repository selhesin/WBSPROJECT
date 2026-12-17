from datetime import date
import pandas as pd
import plotly.express as px
import streamlit as st
from cpm_engine import cpm_hesapla, varsayilan_gorevler

st.set_page_config(page_title="WBSProject - CPM Takip", layout="wide")
st.title("WBSProject - Proje Planlama ve Kritik Yol (CPM)")
st.caption("Görev bağımlılıkları, erken/geç tarihler, esneklik (slack) ve Gantt zaman çizelgesi")

if "gorev_df" not in st.session_state:
    st.session_state.gorev_df = varsayilan_gorevler()

with st.sidebar:
    st.header("Proje Ayarları")
    baslangic_tarihi = st.date_input("Proje Başlangıç Tarihi", value=date(2027, 1, 4))

    st.divider()
    st.subheader("CSV İçe / Dışa Aktar")
    yuklenen_csv = st.file_uploader("Görev CSV dosyası yükle", type=["csv"])
    if yuklenen_csv is not None:
        df_csv = pd.read_csv(yuklenen_csv)
        beklenen_kolonlar = {"id", "gorev", "sure", "oncul", "ilerleme"}
        if beklenen_kolonlar.issubset(set(df_csv.columns)):
            st.session_state.gorev_df = df_csv[["id", "gorev", "sure", "oncul", "ilerleme"]]
            st.success("CSV başarıyla yüklendi.")
        else:
            st.error("CSV sütunları şu şekilde olmalı: id, gorev, sure, oncul, ilerleme")

    if st.button("Varsayılan Örneğe Dön"):
        st.session_state.gorev_df = varsayilan_gorevler()
        st.rerun()

st.subheader("1. Görev Listesi ve Bağımlılıklar")
st.caption("Birden fazla öncülü virgülle ayırarak yazabilirsin (örnek: G2,G3). En alttan yeni satır ekleyebilirsin.")

duzenlenen_df = st.data_editor(
    st.session_state.gorev_df,
    num_rows="dynamic",
    use_container_width=True,
    column_config={
        "id": st.column_config.TextColumn("Görev ID", required=True),
        "gorev": st.column_config.TextColumn("Görev Adı", required=True),
        "sure": st.column_config.NumberColumn("Süre (Gün)", min_value=0, step=1, required=True),
        "oncul": st.column_config.TextColumn("Öncüller (örn. G1 veya G2,G3)"),
        "ilerleme": st.column_config.NumberColumn("İlerleme (%)", min_value=0, max_value=100, step=5),
    },
    key="editor_gorevler",
)
st.session_state.gorev_df = duzenlenen_df

try:
    df_sonuc = cpm_hesapla(duzenlenen_df)
except ValueError as hata:
    st.error(f"Planlama Hatası: {hata}")
    st.stop()

if df_sonuc.empty:
    st.info("Hesaplama için en az bir görev gir.")
    st.stop()

toplam_gun = int(df_sonuc["EF"].max())
kritik_zincir = " -> ".join(df_sonuc.loc[df_sonuc["Kritik"] == "EVET", "id"].tolist())
kritik_adet = int((df_sonuc["Kritik"] == "EVET").sum())
ort_ilerleme = float(df_sonuc["ilerleme"].mean())

st.subheader("2. Proje Özeti")
k1, k2, k3, k4 = st.columns(4)
k1.metric("Toplam Süre", f"{toplam_gun} Gün")
k2.metric("Kritik Görev", f"{kritik_adet} / {len(df_sonuc)}")
k3.metric("Ortalama İlerleme", f"%{ort_ilerleme:.1f}")
k4.metric("Kritik Yol", kritik_zincir if kritik_zincir else "-")

st.subheader("3. Gantt Zaman Çizelgesi")
ts_baslangic = pd.Timestamp(baslangic_tarihi)
fig = px.timeline(
    df_sonuc,
    x_start=ts_baslangic + pd.to_timedelta(df_sonuc["ES"], unit="D"),
    x_end=ts_baslangic + pd.to_timedelta(df_sonuc["EF"], unit="D"),
    y="gorev",
    color="Kritik",
    color_discrete_map={"EVET": "#d93025", "HAYIR": "#1a73e8"},
    hover_data=["id", "sure", "oncul", "ES", "EF", "Esneklik", "ilerleme"],
)
fig.update_yaxes(autorange="reversed")
fig.update_layout(height=360, margin=dict(l=10, r=10, t=30, b=10))
st.plotly_chart(fig, use_container_width=True)

st.subheader("4. CPM Hesap Tablosu")
st.dataframe(df_sonuc, use_container_width=True, hide_index=True)

csv_cikti = df_sonuc.to_csv(index=False).encode("utf-8-sig")
st.download_button(
    label="CPM Tablosunu CSV Olarak İndir",
    data=csv_cikti,
    file_name="wbsproject_cpm_cikti.csv",
    mime="text/csv",
)
