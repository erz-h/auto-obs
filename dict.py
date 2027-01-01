# ============================================================
# CLOUD COVER - N (WMO 2700)
# ============================================================

CLOUD_COVER_OKTAS = {
    None: "",
    0: "0 - Langit cerah tanpa awan",
    1: "1 - Awan 1 oktas atau kurang",
    2: "2 - Awan 2 oktas",
    3: "3 - Awan 3 oktas",
    4: "4 - Awan 4 oktas",
    5: "5 - Awan 5 oktas",
    6: "6 - Awan 6 oktas",
    7: "7 - Awan 7 oktas",
    8: "8 - Langit tertutup awan seluruhnya",
    9: "9 - Langit tidak terlihat",
    "/": "/ - Tidak dapat ditentukan",
}


# ============================================================
# LOW CLOUD TYPE - CL
# ============================================================

CLOUD_LOW_TYPE_CL = {
    None: "",
    0: "0 - Tidak ada awan rendah",
    1: "1 - Cu kecil yang terpisah-pisah",
    2: "2 - Cu sedang atau berkembang tinggi",
    3: "3 - Cb dengan puncak tidak berserat",
    4: "4 - Sc yang terbentuk dari Cu",
    5: "5 - Sc yang tidak terbentuk dari Cu",
    6: "6 - St berupa lapisan awan rata atau terputus",
    7: "7 - St atau Cu yang tampak akibat cuaca buruk",
    8: "8 - Cu dan Sc dengan dasar awan berbeda",
    9: "9 - Cb dengan puncak berbentuk landasan",
    "/": "/ - Jenis awan tidak dapat ditentukan",
}


# ============================================================
# LOW CLOUD GENUS - WMO 0500
# ============================================================

LOW_CLOUD_GENUS = {
    None: "",
    6: "6 - Sc (Stratocumulus)",
    7: "7 - St (Stratus)",
    8: "8 - Cu (Cumulus)",
    9: "9 - Cb (Cumulonimbus)",
    "/": "/ - Jenis awan tidak dapat ditentukan",
}


# ============================================================
# MEDIUM CLOUD TYPE - CM
# ============================================================

CLOUD_MED_TYPE_CM = {
    None: "",
    0: "0 - Tidak ada awan menengah",
    1: "1 - As tipis, umumnya tidak menutupi Matahari",
    2: "2 - As tebal atau Ns yang menutupi langit",
    3: "3 - Ac tipis yang tidak banyak berubah",
    4: "4 - Ac berbentuk lensa atau ikan",
    5: "5 - Ac berupa lapisan atau pita yang menyebar",
    6: "6 - Ac yang terbentuk dari perkembangan Cu atau Cb",
    7: "7 - Ac tebal atau berlapis-lapis",
    8: "8 - Ac dengan bagian atas menggumpal seperti menara",
    9: "9 - Ac dengan bentuk tidak beraturan pada beberapa lapisan",
    "/": "/ - Jenis awan tidak dapat ditentukan",
}


# ============================================================
# MEDIUM CLOUD GENUS
# ============================================================

MED_CLOUD_GENUS = {
    None: "",
    3: "3 - Ac (Altocumulus)",
    4: "4 - As (Altostratus)",
    5: "5 - Ns (Nimbostratus)",
    "/": "/ - Jenis awan tidak dapat ditentukan",
}


# ============================================================
# HIGH CLOUD TYPE - CH
# ============================================================

CLOUD_HIGH_TYPE_CH = {
    None: "",
    0: "0 - Tidak ada awan tinggi",
    1: "1 - Ci tipis berupa serat atau ekor",
    2: "2 - Ci tebal berupa gumpalan",
    3: "3 - Ci yang berasal dari puncak Cb",
    4: "4 - Ci yang menyebar dan semakin tebal",
    5: "5 - Ci atau Cs yang menyebar ≤ 4 oktas",
    6: "6 - Ci atau Cs yang menyebar ≥ 5 oktas",
    7: "7 - Cs yang menutupi seluruh langit",
    8: "8 - Cs yang tidak menutupi seluruh langit",
    9: "9 - Cc (Cirrocumulus) yang tampak dominan",
    "/": "/ - Jenis awan tidak dapat ditentukan",
}


# ============================================================
# HIGH CLOUD GENUS
# ============================================================

HIGH_CLOUD_GENUS = {
    None: "",
    0: "0 - Ci (Cirrus)",
    1: "1 - Cc (Cirrocumulus)",
    2: "2 - Cs (Cirrostratus)",
    "/": "/ - Jenis awan tidak dapat ditentukan",
}


# ============================================================
# CLOUD DIRECTION
# ============================================================

CLOUD_DIRECTION = {
    None: "",
    0: "0 - Diam atau tidak bergerak (STNR)",
    1: "1 - Timur Laut (NE)",
    2: "2 - Timur (E)",
    3: "3 - Tenggara (SE)",
    4: "4 - Selatan (S)",
    5: "5 - Barat Daya (SW)",
    6: "6 - Barat (W)",
    7: "7 - Barat Laut (NW)",
    8: "8 - Utara (N)",
    9: "9 - Semua arah atau tidak dapat ditentukan",
    "/": "/ - Tidak dapat ditentukan",
}


# ============================================================
# CLOUD LAYER OKTAS
# ============================================================

LAYER_OKTAS = {
    None: "",
    0: "0 - Tidak ada awan",
    1: "1 - 1 oktas",
    2: "2 - 2 oktas",
    3: "3 - 3 oktas",
    4: "4 - 4 oktas",
    5: "5 - 5 oktas",
    6: "6 - 6 oktas",
    7: "7 - 7 oktas",
    8: "8 - 8 oktas",
    9: "9 - Langit tidak terlihat",
    "/": "/ - Tidak dapat ditentukan",
}


# ============================================================
# PAST WEATHER - W1 / W2
# ============================================================

PAST_WEATHER_W = {
    None: "",
    0: "0 - Umumnya cerah atau sedikit berawan",
    1: "1 - Berawan berubah-ubah",
    2: "2 - Umumnya berawan atau banyak awan",
    3: "3 - Badai debu atau badai pasir",
    4: "4 - Kabut atau haze tebal",
    5: "5 - Gerimis",
    6: "6 - Hujan",
    7: "7 - Salju",
    8: "8 - Hujan shower",
    9: "9 - Guntur atau badai guntur",
    "/": "/ - Cuaca lalu tidak dapat diamati",
}


# ============================================================
# PRESENT WEATHER - WW
# ============================================================

PRESENT_WEATHER_WW = {
    None: "",
    0: "00 - Clear sky",
    1: "01 - Cloud Decr",
    2: "02 - Cloud Unch",
    3: "03 - Cloud Incr",
    4: "04 - Smoke",
    5: "05 - Haze",
    10: "10 - Mist",
    13: "13 - Lightning",
    14: "14 - Prec in sight >5km",
    15: "15 - Prec in sight <5km",
    16: "16 - Prec in sight 1km",
    17: "17 - Ts no Prec",
    21: "21 - ReRa",
    25: "25 - Shower",
    29: "29 - Re Ts",
    60: "60 - Int -Ra",
    61: "61 - Cont -Ra",
    62: "62 - Int Ra",
    63: "63 - Cont Ra",
    64: "64 - Int +Ra",
    65: "65 - Cont +Ra",
    89: "89 - SH -Hail",
    91: "91 - -Ra ReTs",
    92: "92 - Ra ReTs",
    95: "95 - TSRA",
}


# ============================================================
# CLOUD ELEVATION ANGLE - EC (WMO 1004)
# ============================================================

CLOUD_ELEVATION_ANGLE_EC = {
    None: "",
    0: "0 - Puncak awan tidak terlihat",
    1: "1 - Lebih dari 45°",
    2: "2 - Sekitar 30°",
    3: "3 - Sekitar 20°",
    4: "4 - Sekitar 15°",
    5: "5 - Sekitar 12°",
    6: "6 - Sekitar 9°",
    7: "7 - Sekitar 7°",
    8: "8 - Sekitar 6°",
    9: "9 - Kurang dari 5°",
    "/": "/ - Tidak diamati",
}


# ============================================================
# CLOUD TRUE DIRECTION - DA (WMO 0700)
# ============================================================

CLOUD_TRUE_DIRECTION_DA = {
    None: "",
    0: "0 - Diam atau tidak bergerak",
    1: "1 - Timur Laut (45°)",
    2: "2 - Timur (90°)",
    3: "3 - Tenggara (135°)",
    4: "4 - Selatan (180°)",
    5: "5 - Barat Daya (225°)",
    6: "6 - Barat (270°)",
    7: "7 - Barat Laut (315°)",
    8: "8 - Utara (360°)",
    9: "9 - Semua arah atau tidak diketahui",
    "/": "/ - Tidak dilaporkan",
}