"""BMKG & WMO Synoptic Observation Code Tables and UI Dropdown Mappings."""

# Bagian Langit Tertutup Awan (Total Cloud Cover - N)
CLOUD_COVER_OKTAS = {
    None: "",
    0: "0 - Langit cerah (0 oktas)",
    1: "1 - 1 okta",
    2: "2 - 2 oktas",
    3: "3 - 3 oktas",
    4: "4 - 4 oktas",
    5: "5 - 5 oktas",
    6: "6 - 6 oktas",
    7: "7 - 7 oktas",
    8: "8 - 8 oktas",
    9: "9 - Langit tertutup kabut atau fenomena cuaca lainnya",
    "/": "/ - Tidak dapat ditentukan selain kabut",
}

# Awan Rendah (CL)
CLOUD_LOW_TYPE_CL = {
    None: "",
    0: "0 - Tidak ada awan Cl",
    1: "1 - Cu tipis no TP",
    2: "2 - Cu with TP",
    3: "3 - Cb no TD",
    4: "4 - Cu Sc",
    5: "5 - Sc",
    6: "6 - Stratus",
    7: "7 - Cu St",
    8: "8 - Cu Sc",
    9: "9 - Cb Sc",
    "/": "/ - Cl tidak terlihat",
}

# Genus Awan Rendah (Jenis Lapisan 1, 2, 3)
LOW_CLOUD_GENUS = {
    None: "",
    6: "6 - Stratocumulus (Sc)",
    7: "7 - Stratus (St)",
    8: "8 - Cumulus (Cu)",
    9: "9 - Cumulonimbus (Cb)",
    "/": "/ - Cloud not visible",
}

# Awan Menengah (CM)
CLOUD_MED_TYPE_CM = {
    None: "",
    0: "0 - Tidak ada awan Cm",
    1: "1 - As tipis",
    2: "2 - As/Ns",
    3: "3 - Ac satu lapisan",
    4: "4 - Ac terpisah",
    5: "5 - Ac bentuk pias ++",
    6: "6 - Ac dari CuCb",
    7: "7 - Ac tebal/Ns",
    8: "8 - Ac berkas2 kecil",
    9: "9 - Ac berbagai lapisan",
    "/": "/ - Cm tidak terlihat",
}

# Genus Awan Menengah
MED_CLOUD_GENUS = {
    None: "",
    3: "3 - Altocumulus (Ac)",
    4: "4 - Altostratus (As)",
    5: "5 - Nimbostratus (Ns)",
    "/": "/ - Cloud not visible",
}

# Awan Tinggi (CH)
CLOUD_HIGH_TYPE_CH = {
    None: "",
    0: "0 - Tidak ada awan Ch",
    1: "1 - Ci tipis",
    2: "2 - Ci padat ++",
    3: "3 - Ci padat dari Cb",
    4: "4 - Ci halus (bulu ayam)",
    5: "5 - Ci Cs < 45°",
    6: "6 - Ci Cs > 45°",
    7: "7 - Ci menutupi langit",
    8: "8 - Ci tidak menutupi seluruh langit",
    9: "9 - Cc dominan",
    "/": "/ - Ch tidak terlihat karena kabut/debu",
}

# Genus Awan Tinggi
HIGH_CLOUD_GENUS = {
    None: "",
    0: "0 - Cirrus (Ci)",
    1: "1 - Cirrocumulus (Cc)",
    2: "2 - Cirrostratus (Cs)",
    "/": "/ - Cloud not visible",
}

# Arah Gerak Awan (Da / Dm / Dh)
CLOUD_DIRECTION = {
    None: "",
    0: "0 - STNR",
    1: "1 - Timur Laut (NE)",
    2: "2 - Timur (E)",
    3: "3 - Tenggara (SE)",
    4: "4 - Selatan (S)",
    5: "5 - Barat Daya (SW)",
    6: "6 - Barat (W)",
    7: "7 - Barat Laut (NW)",
    8: "8 - Utara (N)",
    9: "9 - All Directions",
    "/": "/ - Arah tidak dapat ditentukan",
}

# Okta per Lapisan
LAYER_OKTAS = {
    None: "",
    0: "0 oktas",
    1: "1 oktas",
    2: "2 oktas",
    3: "3 oktas",
    4: "4 oktas",
    5: "5 oktas",
    6: "6 oktas",
    7: "7 oktas",
    8: "8 oktas",
    9: "9 - Langit terhalang",
    "/": "/ - Tidak dapat ditentukan",
}

# -----------------------------------------------------------------------------
# WMO Code Table 4561: Past Weather reported from a manned weather station (W1, W2)
# Cuaca yang Lalu (Periode antara jam pengamatan sebelumnya hingga sekarang)
# -----------------------------------------------------------------------------
PAST_WEATHER_W = {
    None: "",
    0: (
        "0 - Cloudy -"
    ),
    1: (
        "1 - Cloudy +-"
    ),
    2: (
        "2 - Cloudy +"
    ),
    3: "3 - Sandstorm, Duststorm",
    4: "4 - Fog/ thick haze",
    5: "5 - Drizzle",
    6: "6 - Rain",
    7: "7 - Snow",
    8: "8 - Showers",
    9: "9 - Thunderstorms",
    "/": "/ - Cuaca yang lalu tidak dapat diamati",
}

# -----------------------------------------------------------------------------
# WMO Code Table 4677: Present Weather reported from a manned weather station (ww)
# Cuaca Saat Pengamatan
# -----------------------------------------------------------------------------
PRESENT_WEATHER_WW = {
    None: "",
    # 00 - 09: Fenomena tanpa presipitasi, kabut, atau debu tebal di stasiun
    0: (
        "00 - Clear sky"
    ),
    1: "01 - Cloud Decr",
    2: "02 - Cloud Unch",
    3: "03 - Cloud Incr",
    4: "04 - Smoke",
    5: "05 - Haze",
    10: "10 - Mist",
    13: "13 - Lighting",
    14: "14 - Prec in sight >5km",
    15: (
        "15 - Prec in sight <5km"
    ),
    16: (
        "16 - Prec in sight 1km"
    ),
    17: (
        "17 - Ts no Prec"
    ),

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

    91: (
        "91 - -Ra ReTs"
    ),
    92: (
        "92 - Ra ReTs"
    ),
    95: "95 - TSRA",
}

# WMO Code Table 1004: Sudut Elevasi Puncak Awan / Fenomena (ec)
CLOUD_ELEVATION_ANGLE_EC = {
    None: "",
    0: "0 - Puncak awan tidak terlihat",
    1: "1 - Sudut elevasi > 45°",
    2: "2 - Sudut elevasi sekitar 30°",
    3: "3 - Sudut elevasi sekitar 20°",
    4: "4 - Sudut elevasi sekitar 15°",
    5: "5 - Sudut elevasi sekitar 12°",
    6: "6 - Sudut elevasi sekitar 9°",
    7: "7 - Sudut elevasi sekitar 7°",
    8: "8 - Sudut elevasi sekitar 6°",
    9: "9 - Sudut elevasi < 5°",
    "/": "/ - Tidak diamati / tidak dapat ditentukan",
}

# WMO Code Table 0700: Arah Sebenarnya / True Direction (Da)
CLOUD_TRUE_DIRECTION_DA = {
    None: "",
    0: "0 - Diam / Tidak bergerak (Stationary)",
    1: "1 - Timur Laut (NE / 45°)",
    2: "2 - Timur (E / 90°)",
    3: "3 - Tenggara (SE / 135°)",
    4: "4 - Selatan (S / 180°)",
    5: "5 - Barat Daya (SW / 225°)",
    6: "6 - Barat (W / 270°)",
    7: "7 - Barat Laut (NW / 315°)",
    8: "8 - Utara (N / 360°)",
    9: "9 - Semua arah / Tidak menentu / Tidak diketahui",
    "/": "/ - Tidak dilaporkan",
}