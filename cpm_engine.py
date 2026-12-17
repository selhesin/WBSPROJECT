import pandas as pd


def varsayilan_gorevler() -> pd.DataFrame:
    return pd.DataFrame([
        {"id": "G1", "gorev": "KDV İADE", "sure": 4, "oncul": "", "ilerleme": 100},
        {"id": "G2", "gorev": "Veri Toplama", "sure": 5, "oncul": "G1", "ilerleme": 80},
        {"id": "G3", "gorev": "Teknik Analiz", "sure": 6, "oncul": "G1", "ilerleme": 50},
        {"id": "G4", "gorev": "Kontrol ve Mutabakat", "sure": 4, "oncul": "G2,G3", "ilerleme": 0},
        {"id": "G5", "gorev": "Teslim", "sure": 2, "oncul": "G4", "ilerleme": 0},
    ])


def cpm_hesapla(df_girdi: pd.DataFrame) -> pd.DataFrame:
    if df_girdi.empty:
        return pd.DataFrame(
            columns=[
                "id", "gorev", "sure", "oncul", "ilerleme",
                "ES", "EF", "LS", "LF", "Esneklik", "Kritik"
            ]
        )

    dugum = {}
    satir_sirasi = []

    for _, satir in df_girdi.iterrows():
        tid = str(satir.get("id", "")).strip()
        if not tid:
            raise ValueError("Her görev satırında boş olmayan bir 'id' olmalıdır.")
        if tid in dugum:
            raise ValueError(f"Tekrarlanan görev ID bulundu: '{tid}'")

        gorev_adi = str(satir.get("gorev", tid)).strip() or tid
        sure = int(satir.get("sure", 1))
        if sure < 0:
            raise ValueError(f"'{tid}' görevinin süresi negatif olamaz.")

        oncul_ham = satir.get("oncul", "")
        oncul_str = "" if pd.isna(oncul_ham) else str(oncul_ham)
        oncul = [x.strip() for x in oncul_str.split(",") if x.strip()]

        ilerleme_ham = satir.get("ilerleme", 0)
        ilerleme = 0.0 if pd.isna(ilerleme_ham) else float(ilerleme_ham)
        ilerleme = max(0.0, min(100.0, ilerleme))

        dugum[tid] = {
            "gorev": gorev_adi,
            "sure": sure,
            "oncul": oncul,
            "ilerleme": ilerleme,
            "ardil": [],
            "es": 0,
            "ef": 0,
            "ls": 0,
            "lf": 0,
        }
        satir_sirasi.append(tid)

    # Öncül kontrolü ve ardıl eşleştirme
    for tid, d in dugum.items():
        for p in d["oncul"]:
            if p not in dugum:
                raise ValueError(f"'{tid}' görevinin öncülü '{p}' görev listesinde bulunamadı.")
            dugum[p]["ardil"].append(tid)

    # Topolojik sıralama (Kahn) ve döngü kontrolü
    derece = {tid: len(d["oncul"]) for tid, d in dugum.items()}
    kuyruk = [tid for tid, deg in derece.items() if deg == 0]
    sirali = []

    while kuyruk:
        aktif = kuyruk.pop(0)
        sirali.append(aktif)
        for a in dugum[aktif]["ardil"]:
            derece[a] -= 1
            if derece[a] == 0:
                kuyruk.append(a)

    if len(sirali) != len(dugum):
        raise ValueError("Görev bağımlılıklarında döngüsel bağımlılık (cycle) tespit edildi!")

    # Forward pass (Erken Başlangıç / Erken Bitiş)
    for tid in sirali:
        es = max([dugum[p]["ef"] for p in dugum[tid]["oncul"]], default=0)
        dugum[tid]["es"] = es
        dugum[tid]["ef"] = es + dugum[tid]["sure"]

    proje_sonu = max([d["ef"] for d in dugum.values()], default=0)

    # Backward pass (Geç Bitiş / Geç Başlangıç)
    for tid in reversed(sirali):
        lf = min([dugum[a]["ls"] for a in dugum[tid]["ardil"]], default=proje_sonu)
        dugum[tid]["lf"] = lf
        dugum[tid]["ls"] = lf - dugum[tid]["sure"]

    cikti = []
    for tid in satir_sirasi:
        d = dugum[tid]
        slack = d["ls"] - d["es"]
        cikti.append({
            "id": tid,
            "gorev": d["gorev"],
            "sure": d["sure"],
            "oncul": ",".join(d["oncul"]),
            "ilerleme": d["ilerleme"],
            "ES": d["es"],
            "EF": d["ef"],
            "LS": d["ls"],
            "LF": d["lf"],
            "Esneklik": slack,
            "Kritik": "EVET" if slack == 0 else "HAYIR",
        })

    return pd.DataFrame(cikti)
