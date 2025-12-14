import math
import streamlit as st

# -----------------------------
# Pomocnicze funkcje obliczeniowe ACI 318-19 (punching)
# -----------------------------

def size_effect_lambda_s(d_in):
    """
    ACI 318-19, 22.5.5.1.3 – przybliżona implementacja:
    λs = 1 / sqrt(1 + d/10")  <= 1.0
    """
    lam_s = 1.0 / math.sqrt(1.0 + d_in / 10.0)
    return min(lam_s, 1.0)


def aci_punching_capacity_SI(
    fc_MPa: float,
    d_mm: float,
    bo_mm: float,
    beta: float,
    alpha_s: float,
    lam: float = 1.0,
    Avs_mm2_per_perim: float = 0.0,
    sr_mm: float = 0.0,
    fy_MPa: float = 0.0,
    reinf_type: str = "none",
    phi: float = 0.75,
):
    """
    Oblicza nośność na przebicie wg ACI 318-19 (upraszczająco):
    - bez zbrojenia: vc z Table 22.6.5.2
    - zbrojenie (stirrups / studs): v_n = v_c/2 + v_s albo 0.75 v_c + v_s
      z ograniczeniem v_n ≤ 6√f'c (stirrups) lub 8√f'c (studs)
    Jednostki wejściowe: MPa, mm, kN
    Wyniki: w MPa i kN (oraz współczynnik wykorzystania).
    """

    # --- Konwersje SI -> in-lb (jak w ACI) ---
    fc_psi = fc_MPa * 145.038  # 1 MPa ≈ 145.038 psi
    d_in = d_mm / 25.4
    bo_in = bo_mm / 25.4

    # Size effect λs
    lam_s = size_effect_lambda_s(d_in)

    sqrt_fc = math.sqrt(fc_psi)

    # --- v_c bez zbrojenia wg Table 22.6.5.2 (inch-pound) ---
    # vc [psi] = min:
    # (a) 4 λs λ √f'c
    # (b) (2 + 4/β) λs λ √f'c
    # (c) (2 + αs d / bo) λs λ √f'c
    vc_a = 4.0 * lam_s * lam * sqrt_fc
    vc_b = (2.0 + 4.0 / beta) * lam_s * lam * sqrt_fc
    vc_c = (2.0 + alpha_s * d_in / bo_in) * lam_s * lam * sqrt_fc
    vc = min(vc_a, vc_b, vc_c)  # psi

    # --- Wkład zbrojenia na przebicie v_s [psi] ---
    vs = 0.0
    if (
        reinf_type in ("stirrups", "studs")
        and Avs_mm2_per_perim > 0.0
        and sr_mm > 0.0
        and fy_MPa > 0.0
    ):
        Avs_in2 = Avs_mm2_per_perim / (25.4 ** 2)
        sr_in = sr_mm / 25.4
        fy_psi = fy_MPa * 145.038

        # uproszczony wzór: V_s = (A_vs * f_y * d) / s_r
        # (A_vs = suma pól prętów/studów na jednym obwodzie)
        Vs_kips = Avs_in2 * fy_psi * d_in / sr_in / 1000.0  # kips
        vs = Vs_kips * 1000.0 / (bo_in * d_in)  # psi

    # --- Nominalna wytrzymałość v_n [psi] i ograniczenie maksymalne ---
    if reinf_type == "none":
        vn = vc
        vn_max = vc  # nie ma dodatkowego limitu poza samym vc
    elif reinf_type == "stirrups":
        # ACI 318-14/19 – zbrojenie strzemionami:
        # v_n = v_c/2 + v_s, v_n <= 6√f'c
        vn = vc / 2.0 + vs
        vn_max = 6.0 * lam_s * lam * sqrt_fc
    elif reinf_type == "studs":
        # ACI 318-14/19 – zbrojenie studami:
        # v_n = 0.75 v_c + v_s, v_n <= 8√f'c
        vn = 0.75 * vc + vs
        vn_max = 8.0 * lam_s * lam * sqrt_fc
    else:
        vn = vc
        vn_max = vc

    # Ograniczenie max
    governed_by_vmax = False
    if vn > vn_max:
        vn = vn_max
        governed_by_vmax = True

    # --- Konwersja na MPa i kN ---
    # v [MPa]
    vc_MPa = vc / 145.038
    vn_MPa = vn / 145.038
    vn_max_MPa = vn_max / 145.038

    # V [kN]
    # V = v * b0 * d
    Vc_kips = vc * bo_in * d_in / 1000.0
    Vn_kips = vn * bo_in * d_in / 1000.0
    Vnmax_kips = vn_max * bo_in * d_in / 1000.0
    kips_to_kN = 4.44822
    Vc_kN = Vc_kips * kips_to_kN
    Vn_kN = Vn_kips * kips_to_kN
    Vnmax_kN = Vnmax_kips * kips_to_kN

    # design (φ)
    phi_vn_MPa = phi * vn_MPa
    phi_Vn_kN = phi * Vn_kN

    return {
        "lambda_s": lam_s,
        "vc_MPa": vc_MPa,
        "vn_MPa": vn_MPa,
        "vn_max_MPa": vn_max_MPa,
        "Vc_kN": Vc_kN,
        "Vn_kN": Vn_kN,
        "Vnmax_kN": Vnmax_kN,
        "phi": phi,
        "phi_vn_MPa": phi_vn_MPa,
        "phi_Vn_kN": phi_Vn_kN,
        "governed_by_vmax": governed_by_vmax,
    }


# -----------------------------
# Aplikacja Streamlit
# -----------------------------

st.title("Przebicie płyty żelbetowej wg ACI 318-19 (two-way shear)")

st.markdown(
    """
Aplikacja liczy **nośność na przebicie** płyty przy słupie wg ACI 318-19
(z uproszczeniami):
- bez zbrojenia na przebicie,
- ze zbrojeniem strzemionami lub studami,
- z kontrolą **maksymalnego v<sub>n</sub>** (6√f'c lub 8√f'c).

Jednostki wejściowe: **MPa, mm, kN**.  
Pod spodem wszystko jest przeliczane na inch-pound zgodnie z ACI.
"""
)

st.sidebar.header("Dane geometryczne i materiałowe")

# Beton
fc_MPa = st.sidebar.number_input("f'c [MPa]", min_value=15.0, max_value=80.0, value=40.0, step=1.0)
lam = st.sidebar.number_input("λ – współczynnik betonu (1.0 beton zwykły)", min_value=0.8, max_value=1.2, value=1.0, step=0.05)

# Geometria
d_mm = st.sidebar.number_input("Efektywna wysokość d [mm]", min_value=80.0, max_value=1000.0, value=200.0, step=10.0)
bo_mm = st.sidebar.number_input("Krytyczny obwód b₀ (u1) [mm]", min_value=1000.0, max_value=20000.0, value=4000.0, step=100.0)

# Kolumna / słup
col_type = st.sidebar.selectbox(
    "Typ słupa / podpory",
    options=["środkowy (interior)", "krawędziowy (edge)", "narożny (corner)"],
)

if col_type == "środkowy (interior)":
    alpha_s_default = 40.0
elif col_type == "krawędziowy (edge)":
    alpha_s_default = 30.0
else:
    alpha_s_default = 20.0

alpha_s = st.sidebar.number_input("α_s (zgodnie z ACI – 40/30/20)", min_value=10.0, max_value=60.0, value=alpha_s_default, step=1.0)

beta = st.sidebar.number_input("β = stosunek dłuższego boku obciążenia do krótszego [-]", min_value=1.0, max_value=5.0, value=1.0, step=0.1)

st.sidebar.header("Zbrojenie na przebicie")

reinf_type = st.sidebar.selectbox(
    "Rodzaj zbrojenia na przebicie",
    options=["brak", "strzemiona", "gwoździe/stud shear"],
)

Avs_mm2_per_perim = 0.0
sr_mm = 0.0
fy_MPa = 0.0

if reinf_type != "brak":
    Avs_mm2_per_perim = st.sidebar.number_input(
        "∑A_vs na jeden obwód zbrojenia [mm²]",
        min_value=0.0,
        max_value=50000.0,
        value=1500.0,
        step=50.0,
        help="Suma pól wszystkich prętów/studów przecinających jedną linię obwodu (np. jedno 'okablowanie' strzemion).",
    )
    sr_mm = st.sidebar.number_input(
        "Rozstaw obwodów zbrojenia s_r [mm]",
        min_value=50.0,
        max_value=500.0,
        value=150.0,
        step=10.0,
        help="Odległość między kolejnymi obwodami strzemion/studów mierzona promieniowo.",
    )
    fy_MPa = st.sidebar.number_input(
        "f_y zbrojenia na przebicie [MPa]",
        min_value=200.0,
        max_value=600.0,
        value=500.0,
        step=10.0,
    )

phi = st.sidebar.number_input("φ – współczynnik bezpieczeństwa dla ścinania", min_value=0.6, max_value=0.85, value=0.75, step=0.01)

st.sidebar.header("Obciążenie")

Vu_kN = st.sidebar.number_input("V_u – siła tnąca na przebicie [kN]", min_value=0.0, max_value=10000.0, value=1000.0, step=50.0)

# -----------------------------
# Obliczenia
# -----------------------------

rt = "none"
if reinf_type == "strzemiona":
    rt = "stirrups"
elif reinf_type == "gwoździe/stud shear":
    rt = "studs"

results = aci_punching_capacity_SI(
    fc_MPa=fc_MPa,
    d_mm=d_mm,
    bo_mm=bo_mm,
    beta=beta,
    alpha_s=alpha_s,
    lam=lam,
    Avs_mm2_per_perim=Avs_mm2_per_perim,
    sr_mm=sr_mm,
    fy_MPa=fy_MPa,
    reinf_type=rt,
    phi=phi,
)

# v_u [MPa]
# v_u = V_u / (b0 * d)
Vu_N = Vu_kN * 1e3
bo_m = bo_mm / 1000.0
d_m = d_mm / 1000.0
if bo_m * d_m > 0:
    vu_MPa = Vu_N / (bo_m * d_m) / 1e6  # Pa -> MPa
else:
    vu_MPa = 0.0

util = Vu_kN / results["phi_Vn_kN"] if results["phi_Vn_kN"] > 0 else 0.0

# -----------------------------
# Wyniki – prezentacja
# -----------------------------

st.subheader("Wyniki obliczeń")

col1, col2 = st.columns(2)

with col1:
    st.markdown("### Naprężenia ścinające")
    st.markdown(f"- v_u = **{vu_MPa:.3f} MPa**")
    st.markdown(f"- v_c (bez zbrojenia) = **{results['vc_MPa']:.3f} MPa**")
    st.markdown(f"- v_n (nominalne) = **{results['vn_MPa']:.3f} MPa**")
    st.markdown(f"- φ · v_n (obliczeniowe) = **{results['phi_vn_MPa']:.3f} MPa**")

with col2:
    st.markdown("### Siły tnące")
    st.markdown(f"- V_u = **{Vu_kN:.1f} kN**")
    st.markdown(f"- V_c (bez zbrojenia) = **{results['Vc_kN']:.1f} kN**")
    st.markdown(f"- V_n (nominalne) = **{results['Vn_kN']:.1f} kN**")
    st.markdown(f"- φ · V_n (obliczeniowe) = **{results['phi_Vn_kN']:.1f} kN**")

st.markdown("---")
st.markdown(f"**Wykorzystanie nośności:** V_u / (φ·V_n) = **{util:.2f}**")

if util <= 1.0:
    st.success("Warunek przebicia **spełniony** (wg przyjętych założeń i uproszczeń).")
else:
    st.error("Warunek przebicia **NIESPEŁNIONY** – konieczne zwiększenie nośności lub redukcja obciążeń.")

st.markdown("---")
st.markdown("### Szczegóły modelu ACI")

st.markdown(
    f"""
- λ_s (size effect) = **{results["lambda_s"]:.3f}**  
- α_s = **{alpha_s:.1f}** (interior 40, edge 30, corner 20)  
- β = **{beta:.2f}**  
- Ograniczenie **v_n,max** = **{results["vn_max_MPa"]:.3f} MPa**  
"""
)

if results["governed_by_vmax"]:
    st.warning("Nośność została ograniczona przez **maksymalny v_n** wg ACI (6√f'c lub 8√f'c).")

st.info(
    """
Uwaga: to jest **narzędzie pomocnicze**:
- stosuje uproszczone zależności z ACI 318-19 (Table 22.6.5.2 i 22.6.6.x),
- nie uwzględnia np. momentu niesymetrycznego (M_unb), interakcji z jednokierunkowym ścinaniem, itp.  
Do projektu wykonawczego traktuj wyniki jako **kontrolne / sanity check** i zawsze porównaj
z własnym arkuszem lub obliczeniami ręcznymi.
"""
)
