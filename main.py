import io
import zipfile
import xml.etree.ElementTree as ET
import numpy as np
import pandas as pd
import streamlit as st
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots

# ─────────────────────────────────────────────
# 페이지 설정 및 스타일
# ─────────────────────────────────────────────
st.set_page_config(
    page_title="우리 학교 극지식물 개체별 생육 차이 분석",
    page_icon="🌱",
    layout="wide"
)

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Noto+Sans+KR:wght@400;500;700&display=swap');
html, body, [class*="css"] {
    font-family: 'Noto Sans KR', 'Malgun Gothic', sans-serif;
}
.summary-box {
    background-color: #f4f7f6;
    border-left: 5px solid #2e7d32;
    padding: 18px 22px;
    border-radius: 6px;
    margin-bottom: 20px;
}
.step-card {
    background-color: #ffffff;
    border: 1px solid #e0e0e0;
    padding: 16px;
    border-radius: 8px;
    height: 100%;
}
</style>
""", unsafe_allow_html=True)

# ─────────────────────────────────────────────
# openpyxl 없이도 .xlsx 파일을 100% 읽어내는 순수 파이썬 리더
# ─────────────────────────────────────────────
def read_xlsx_pure(data_bytes):
    with zipfile.ZipFile(io.BytesIO(data_bytes)) as z:
        shared_strings = []
        if "xl/sharedStrings.xml" in z.namelist():
            root = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in root.findall(".//{*}si"):
                texts = [t.text or "" for t in si.findall(".//{*}t")]
                shared_strings.append("".join(texts))

        sheet_files = sorted([
            f for f in z.namelist()
            if f.startswith("xl/worksheets/sheet") and f.endswith(".xml")
        ])
        if not sheet_files:
            return pd.DataFrame()

        root = ET.fromstring(z.read(sheet_files[0]))
        rows = []
        for row in root.findall(".//{*}row"):
            row_vals = {}
            for c in row.findall("{*}c"):
                ref = c.attrib.get("r", "")
                col_letters = "".join(ch for ch in ref if ch.isalpha())
                col_idx = 0
                for ch in col_letters:
                    col_idx = col_idx * 26 + (ord(ch.upper()) - ord("A") + 1)
                col_idx -= 1

                t_type = c.attrib.get("t", "")
                v_el = c.find("{*}v")
                is_el = c.find("{*}is")
                val = None
                if t_type == "s" and v_el is not None and v_el.text is not None:
                    val = shared_strings[int(v_el.text)]
                elif t_type == "inlineStr" and is_el is not None:
                    val = "".join(t.text or "" for t in is_el.findall(".//{*}t"))
                elif v_el is not None and v_el.text is not None:
                    val = v_el.text
                if col_idx >= 0:
                    row_vals[col_idx] = val
            if row_vals:
                max_c = max(row_vals.keys())
                rows.append([row_vals.get(i, None) for i in range(max_c + 1)])

        if len(rows) < 2:
            return pd.DataFrame()
        return pd.DataFrame(rows[1:], columns=rows[0])

def read_data_file(file):
    name = file.name.lower()
    data = file.getvalue()
    if name.endswith(".xlsx") or name.endswith(".xls") or data[:2] == b"PK":
        try:
            return read_xlsx_pure(data)
        except Exception:
            try:
                return pd.read_excel(io.BytesIO(data))
            except Exception:
                pass
    for enc in ("utf-8-sig", "cp949", "euc-kr"):
        try:
            return pd.read_csv(io.BytesIO(data), encoding=enc)
        except Exception:
            pass
    return pd.DataFrame()

# ─────────────────────────────────────────────
# 열 이름 및 데이터 형식 표준화 함수 (최신 패키지 호환 안정성 강화)
# ─────────────────────────────────────────────
def std_cols(df):
    if df is None or df.empty:
        return pd.DataFrame()
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    rename = {}
    for c in df.columns:
        k = (
            c.lower()
            .replace(" ", "")
            .replace("_", "")
            .replace("(", "")
            .replace(")", "")
            .replace("장", "")
            .replace("mm", "")
            .replace("g", "")
        )
        if any(w in k for w in ("time", "categories", "시간", "날짜", "datetime", "date")):
            rename[c] = "time"
        elif "watertemp" in k or "수온" in k or "물온도" in k:
            rename[c] = "수온"
        elif any(w in k for w in ("temperature", "temp", "온도")):
            rename[c] = "temperature"
        elif any(w in k for w in ("humidity", "습도")):
            rename[c] = "humidity"
        elif "ph" in k:
            rename[c] = "ph"
        elif "ec" in k:
            rename[c] = "ec"
        elif "co2" in k or "이산화탄소" in k:
            rename[c] = "CO2"
        elif "생중량" in k:
            rename[c] = "생중량"
        elif "잎" in k:
            rename[c] = "잎 수"
        elif "지상부길이" in k or ("지상부" in k and "길이" in k):
            rename[c] = "지상부 길이"
        elif "지하부길이" in k or ("지하부" in k and "길이" in k):
            rename[c] = "지하부 길이"
        elif "지상부질량" in k or ("지상부" in k and ("질량" in k or "무게" in k)):
            rename[c] = "지상부 질량"
        elif "지하부질량" in k or ("지하부" in k and ("질량" in k or "무게" in k)):
            rename[c] = "지하부 질량"
        elif "개체" in k:
            rename[c] = "개체번호"
    df = df.rename(columns=rename)

    for c in df.columns:
        if c in ("time", "개체번호"):
            continue
        if not pd.api.types.is_numeric_dtype(df[c]):
            num = pd.to_numeric(
                df[c].astype(str).str.replace(",", "").str.extract(r"(-?\d+\.?\d*)")[0],
                errors="coerce",
            )
            if num.notna().mean() >= 0.5:
                df[c] = num

    if "생중량" not in df.columns and {"지상부 질량", "지하부 질량"} <= set(df.columns):
        df["생중량"] = df["지상부 질량"] + df["지하부 질량"]

    # 날짜 파싱 오류 방지형 안전 변환 로직
    if "time" in df.columns:
        t_raw = df["time"]
        if pd.api.types.is_numeric_dtype(t_raw):
            df["time"] = pd.to_datetime(t_raw, unit="D", origin="1899-12-30", errors="coerce")
        else:
            t_str = t_raw.astype(str).str.strip()
            num_t = pd.to_numeric(t_str, errors="coerce")
            is_serial = num_t.notna() & (num_t > 20000) & (num_t < 100000)
            
            parsed = pd.to_datetime(t_str, errors="coerce", format="mixed")
            if is_serial.any():
                serial_dt = pd.to_datetime(num_t[is_serial], unit="D", origin="1899-12-30", errors="coerce")
                parsed = parsed.fillna(serial_dt)
            
            bad = parsed.isna() & t_str.str.match(r"^\d{8}_\d{1,2}$")
            if bad.any():
                parts = t_str[bad].str.split("_", expand=True)
                custom_dt = pd.to_datetime(parts[0], format="%Y%m%d", errors="coerce") + pd.to_timedelta(parts[1].astype(int, errors="coerce"), unit="h")
                parsed = parsed.fillna(custom_dt)
            df["time"] = parsed
    return df

def pair_env_growth(df_a, df_b):
    growth_keys = {"생중량", "잎 수", "지상부 길이", "지하부 길이", "개체번호"}
    if len(growth_keys & set(df_a.columns)) >= 2:
        return df_b, df_a
    return df_a, df_b

def set_fig_font(fig):
    fig.update_layout(font=dict(family="Malgun Gothic, Apple SD Gothic Neo, sans-serif"))

# ─────────────────────────────────────────────
# 사이드바: 4개 파일 업로드
# ─────────────────────────────────────────────
st.sidebar.title("📁 실험 데이터 업로드")
st.sidebar.caption("미생물 미처리구와 처리구의 환경·생육 데이터 총 4개를 업로드하세요.")

st.sidebar.markdown("---")
st.sidebar.subheader("1️⃣ 미생물 미처리구 (대조군)")
unt_env_file = st.sidebar.file_uploader("미처리구 환경 데이터", type=["csv", "xlsx", "xls"], key="unt_env")
unt_growth_file = st.sidebar.file_uploader("미처리구 생육 결과 데이터", type=["csv", "xlsx", "xls"], key="unt_growth")

st.sidebar.markdown("---")
st.sidebar.subheader("2️⃣ 미생물 처리구 (실험군)")
tr_env_file = st.sidebar.file_uploader("처리구 환경 데이터", type=["csv", "xlsx", "xls"], key="tr_env")
tr_growth_file = st.sidebar.file_uploader("처리구 생육 결과 데이터", type=["csv", "xlsx", "xls"], key="tr_growth")

# ─────────────────────────────────────────────
# 메인 헤더
# ─────────────────────────────────────────────
st.title("🌱 우리 학교 극지식물 개체별 생육 차이 분석")
st.markdown("**인천아라고등학교 극지식물 재배 실험 결과 대시보드** | 미생물 처리 여부에 따른 생육 비교 및 핵심 생장 요인 분석")

if not (unt_env_file and unt_growth_file and tr_env_file and tr_growth_file):
    st.info("👈 왼쪽 사이드바에서 **미생물 미처리구(환경·생육)**와 **미생물 처리구(환경·생육)** 파일 4개를 모두 업로드하면 분석 결과가 나타납니다.")
    st.stop()

raw_unt_1 = std_cols(read_data_file(unt_env_file))
raw_unt_2 = std_cols(read_data_file(unt_growth_file))
unt_env_df, unt_growth_df = pair_env_growth(raw_unt_1, raw_unt_2)

raw_tr_1 = std_cols(read_data_file(tr_env_file))
raw_tr_2 = std_cols(read_data_file(tr_growth_file))
tr_env_df, tr_growth_df = pair_env_growth(raw_tr_1, raw_tr_2)

# ─────────────────────────────────────────────
# 발표용 4단계 탭 구성
# ─────────────────────────────────────────────
tab1, tab2, tab3, tab4 = st.tabs([
    "📋 실험 개요",
    "🌿 미생물 처리 효과 비교",
    "📈 생중량 결정 핵심 요인",
    "💡 한계점 및 결론"
])

# =====================================================================
# 탭 1: 실험 개요
# =====================================================================
with tab1:
    st.markdown("### 🎯 연구 배경 및 가설")
    st.markdown("""
    <div class="summary-box">
        <b>왜 이 실험을 했나요?</b><br>
        극지식물은 저온·건조 등 극한 환경에 적응한 식물로 미래 작물 개발과 기후변화 연구의 중요한 지표입니다. 
        스마트팜에서 뿌리 주변 미생물이 양분 흡수와 뿌리 발달을 도와 생육을 촉진할 수 있는지 확인하고자 했습니다.<br><br>
        <b>📌 실험 가설:</b> <i>"동일한 스마트팜 환경에서 미생물을 처리한 그룹(처리구)이 처리하지 않은 그룹(미처리구)보다 평균 생중량이 더 높을 것이다."</i>
    </div>
    """, unsafe_allow_html=True)

    st.markdown("### 🧪 실험 설계 및 데이터 구성")
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.markdown("""
        <div class="step-card">
            <h4>⏱️ 재배 기간</h4>
            <p><b>2026.07.13 ~ 09.21</b><br>총 71일간 1시간 간격 측정<br>(그룹별 1,682개 시점)</p>
        </div>
        """, unsafe_allow_html=True)
    with c2:
        st.markdown("""
        <div class="step-card">
            <h4>🌱 미생물 미처리구</h4>
            <p><b>총 33개체 (대조군)</b><br>미생물을 투입하지 않은<br>일반 스마트팜 수경재배</p>
        </div>
        """, unsafe_allow_html=True)
    with c3:
        st.markdown("""
        <div class="step-card">
            <h4>🌿 미생물 처리구</h4>
            <p><b>총 33개체 (실험군)</b><br>뿌리 생육 촉진을 위해<br>미생물을 처리한 재배구</p>
        </div>
        """, unsafe_allow_html=True)
    with c4:
        st.markdown("""
        <div class="step-card">
            <h4>📏 측정 지표</h4>
            <p><b>환경 6종 + 생육 4종</b><br>온·습도, EC, pH, 수온, CO₂<br>잎 수, 지상/지하부 길이, 생중량</p>
        </div>
        """, unsafe_allow_html=True)

    st.divider()
    st.markdown("### 🌡️ 두 그룹의 스마트팜 재배 환경 비교")
    st.caption("두 그룹의 환경 조건이 얼마나 동일하게 유지되었는지 평균과 표준편차로 확인했습니다.")

    env_items = [
        ("temperature", "온도 (℃)"),
        ("humidity", "습도 (%)"),
        ("ec", "EC (양분 농도)"),
        ("ph", "pH (산성도)"),
        ("수온", "물 온도 (℃)"),
        ("CO2", "CO₂ 농도 (ppm)")
    ]
    env_rows = []
    for col, label in env_items:
        u_mean = f"{unt_env_df[col].mean():.2f}" if col in unt_env_df.columns else "-"
        u_std = f"± {unt_env_df[col].std():.2f}" if col in unt_env_df.columns else ""
        t_mean = f"{tr_env_df[col].mean():.2f}" if col in tr_env_df.columns else "-"
        t_std = f"± {tr_env_df[col].std():.2f}" if col in tr_env_df.columns else ""
        note = "⚠️ 평균 약 2.6℃ 차이 발생" if col == "수온" else "✅ 두 그룹 조건 동일"
        env_rows.append({
            "환경 변수": label,
            "미생물 미처리구 (평균 ± 표준편차)": f"{u_mean} {u_std}",
            "미생물 처리구 (평균 ± 표준편차)": f"{t_mean} {t_std}",
            "비고": note
        })
    st.dataframe(pd.DataFrame(env_rows), use_container_width=True, hide_index=True)

    if "time" in unt_env_df.columns and "time" in tr_env_df.columns:
        st.markdown("#### 📉 재배 기간 중 주요 환경 변화 (일평균 물 온도 및 pH)")
        u_daily = unt_env_df.dropna(subset=["time"]).set_index("time").resample("D").mean(numeric_only=True).reset_index()
        t_daily = tr_env_df.dropna(subset=["time"]).set_index("time").resample("D").mean(numeric_only=True).reset_index()

        fig_env = make_subplots(rows=1, cols=2, subplot_titles=["일평균 물 온도 (℃)", "일평균 pH 변화 (양액 교체 주기)"])
        if "수온" in u_daily.columns and "수온" in t_daily.columns:
            fig_env.add_trace(go.Scatter(x=u_daily["time"], y=u_daily["수온"], name="미생물 미처리구", line=dict(color="#7f8c8d", width=2.5)), row=1, col=1)
            fig_env.add_trace(go.Scatter(x=t_daily["time"], y=t_daily["수온"], name="미생물 처리구", line=dict(color="#2ecc71", width=2.5)), row=1, col=1)
        if "ph" in u_daily.columns and "ph" in t_daily.columns:
            fig_env.add_trace(go.Scatter(x=u_daily["time"], y=u_daily["ph"], name="미생물 미처리구", line=dict(color="#7f8c8d", width=2.5), showlegend=False), row=1, col=2)
            fig_env.add_trace(go.Scatter(x=t_daily["time"], y=t_daily["ph"], name="미생물 처리구", line=dict(color="#2ecc71", width=2.5), showlegend=False), row=1, col=2)

        fig_env.update_layout(height=360, hovermode="x unified", legend=dict(orientation="h", yanchor="bottom", y=1.08, xanchor="right", x=1))
        set_fig_font(fig_env)
        st.plotly_chart(fig_env, use_container_width=True)

# =====================================================================
# 탭 2: 미생물 처리 효과 비교 (가설 검증)
# =====================================================================
with tab2:
    st.markdown("### 🔍 가설 검증: 미생물 처리가 생육 차이를 만들었을까?")
    st.warning("**결론부터 말씀드리면: 미생물 처리 효과는 통계적으로 확인되지 않았습니다 (p = 0.84, 기각).** 두 그룹의 평균과 분포가 거의 동일합니다.")

    metrics_info = [
        ("생중량", "생중량 (g)", "p = 0.84 (차이 없음)"),
        ("잎 수", "잎 수 (장)", "p = 0.40 (차이 없음)"),
        ("지상부 길이", "지상부 길이 (mm)", "p = 0.19 (차이 없음)"),
        ("지하부 길이", "지하부 길이 (mm)", "p = 0.24 (차이 없음)")
    ]
    mcols = st.columns(4)
    for idx, (col, label, p_text) in enumerate(metrics_info):
        u_val = unt_growth_df[col].dropna().mean() if col in unt_growth_df.columns else 0
        t_val = tr_growth_df[col].dropna().mean() if col in tr_growth_df.columns else 0
        with mcols[idx]:
            st.metric(
                label=label,
                value=f"처리 {t_val:.2f} / 미처리 {u_val:.2f}",
                delta=p_text,
                delta_color="off"
            )

    st.divider()

    st.markdown("#### 📦 그룹별 생육 지표 분포 비교 (상자그림 & 개별 개체 분포)")
    st.caption("상자와 평균점(점선)의 높이가 두 그룹 모두 비슷하게 겹쳐 있어, 미생물 처리에 따른 뚜렷한 생육 차이가 없음을 보여줍니다.")

    fig_box = make_subplots(
        rows=2, cols=2,
        subplot_titles=[
            "1. 생중량 (g) [p = 0.84]",
            "2. 잎 수 (장) [p = 0.40]",
            "3. 지상부 길이 (mm) [p = 0.19]",
            "4. 지하부 길이 (mm) [p = 0.24]"
        ],
        vertical_spacing=0.14,
        horizontal_spacing=0.10
    )
    box_positions = [
        ("생중량", 1, 1),
        ("잎 수", 1, 2),
        ("지상부 길이", 2, 1),
        ("지하부 길이", 2, 2)
    ]
    for col, r, c in box_positions:
        if col in unt_growth_df.columns and col in tr_growth_df.columns:
            fig_box.add_trace(go.Box(
                y=unt_growth_df[col].dropna(),
                name="미생물 미처리구",
                marker_color="#7f8c8d",
                boxmean=True,
                boxpoints="all",
                jitter=0.3,
                pointpos=-1.6,
                showlegend=(r == 1 and c == 1)
            ), row=r, col=c)
            fig_box.add_trace(go.Box(
                y=tr_growth_df[col].dropna(),
                name="미생물 처리구",
                marker_color="#2ecc71",
                boxmean=True,
                boxpoints="all",
                jitter=0.3,
                pointpos=-1.6,
                showlegend=(r == 1 and c == 1)
            ), row=r, col=c)

    fig_box.update_layout(
        height=680,
        legend=dict(orientation="h", yanchor="bottom", y=1.05, xanchor="right", x=1)
    )
    set_fig_font(fig_box)
    st.plotly_chart(fig_box, use_container_width=True)

    st.divider()

    if "생중량" in unt_growth_df.columns and "생중량" in tr_growth_df.columns:
        st.markdown("#### 📊 그룹별 생중량 분포 비교 (점선 = 그룹 평균)")
        u_w = unt_growth_df["생중량"].dropna()
        t_w = tr_growth_df["생중량"].dropna()
        u_mean_w = u_w.mean()
        t_mean_w = t_w.mean()

        fig_hist = go.Figure()
        fig_hist.add_trace(go.Histogram(
            x=u_w, name=f"미생물 미처리구 (평균 {u_mean_w:.2f}g)",
            marker_color="#7f8c8d", opacity=0.65, xbins=dict(start=6, end=28, size=2)
        ))
        fig_hist.add_trace(go.Histogram(
            x=t_w, name=f"미생물 처리구 (평균 {t_mean_w:.2f}g)",
            marker_color="#2ecc71", opacity=0.65, xbins=dict(start=6, end=28, size=2)
        ))
        fig_hist.add_vline(x=u_mean_w, line_dash="dash", line_color="#555555", line_width=2.5)
        fig_hist.add_vline(x=t_mean_w, line_dash="dash", line_color="#1e8449", line_width=2.5)

        fig_hist.update_layout(
            barmode="overlay", xaxis_title="생중량 (g)", yaxis_title="개체 수",
            height=380, legend=dict(orientation="h", yanchor="bottom", y=1.05, xanchor="right", x=1)
        )
        set_fig_font(fig_hist)
        st.plotly_chart(fig_hist, use_container_width=True)

# =====================================================================
# 탭 3: 생중량 결정 핵심 요인
# =====================================================================
with tab3:
    st.markdown("### 🏆 그렇다면 무엇이 식물의 생중량을 결정했을까?")
    st.success("**핵심 발견:** 미생물 처리 여부가 아니라 **잎 수**가 생중량을 가르는 가장 결정적인 요인(상관계수 r = 0.59)이었습니다!")

    u_temp = unt_growth_df.copy()
    u_temp["그룹"] = "미생물 미처리구"
    t_temp = tr_growth_df.copy()
    t_temp["그룹"] = "미생물 처리구"
    all_df = pd.concat([u_temp, t_temp], ignore_index=True)

    if "생중량" in all_df.columns:
        sorted_df = all_df.dropna(subset=["생중량"]).sort_values("생중량", ascending=False).reset_index(drop=True)
        n_q = max(1, int(len(sorted_df) * 0.25))
        top_q = sorted_df.head(n_q)
        bot_q = sorted_df.tail(n_q)

        st.markdown(f"#### 🥇 생중량 상위 25%({n_q}개체) vs 하위 25%({n_q}개체) 비교")
        st.caption(f"상위 그룹에는 미처리구 {sum(top_q['그룹']=='미생물 미처리구')}개체·처리구 {sum(top_q['그룹']=='미생물 처리구')}개체가, 하위 그룹에는 미처리구 {sum(bot_q['그룹']=='미생물 미처리구')}개체·처리구 {sum(bot_q['그룹']=='미생물 처리구')}개체가 섞여 있어 처리 여부와는 무관했습니다.")

        q_cols = ["잎 수", "지상부 길이", "지하부 길이", "생중량"]
        q_titles = ["잎 수 (장) [약 1.88배 차이]", "지상부 길이 (mm)", "지하부 길이 (mm)", "생중량 (g) [약 2.11배 차이]"]
        fig_q = make_subplots(rows=1, cols=4, subplot_titles=q_titles)

        for i, col in enumerate(q_cols, 1):
            if col in all_df.columns:
                fig_q.add_trace(go.Bar(
                    x=["상위 25%", "하위 25%"],
                    y=[top_q[col].mean(), bot_q[col].mean()],
                    error_y=dict(type="data", array=[top_q[col].std(), bot_q[col].std()]),
                    marker_color=["#2980b9", "#f39c12"],
                    text=[f"{top_q[col].mean():.1f}", f"{bot_q[col].mean():.1f}"],
                    textposition="auto",
                    showlegend=False
                ), row=1, col=i)

        fig_q.update_layout(height=380)
        set_fig_font(fig_q)
        st.plotly_chart(fig_q, use_container_width=True)

    st.divider()

    col_left, col_right = st.columns([1, 1.3])

    with col_left:
        st.markdown("#### 🔗 생육 지표 간 상관계수 (전체 66개체)")
        corr_cols = [c for c in ["잎 수", "지상부 길이", "지하부 길이", "생중량"] if c in all_df.columns]
        if len(corr_cols) >= 2:
            corr_mat = all_df[corr_cols].corr().round(2)
            fig_hm = px.imshow(
                corr_mat,
                text_auto=True,
                color_continuous_scale="RdBu_r",
                zmin=-1, zmax=1,
                aspect="auto"
            )
            fig_hm.update_layout(height=420, margin=dict(l=10, r=10, t=30, b=10))
            set_fig_font(fig_hm)
            st.plotly_chart(fig_hm, use_container_width=True)

    with col_right:
        st.markdown("#### 📈 잎 수로 생중량 예측하기 (선형회귀 모델)")
        if "잎 수" in all_df.columns and "생중량" in all_df.columns:
            valid = all_df[["잎 수", "생중량", "그룹"]].dropna()
            x = valid["잎 수"].values
            y = valid["생중량"].values
            slope, intercept = np.polyfit(x, y, 1)
            r2 = np.corrcoef(x, y)[0, 1] ** 2

            fig_reg = px.scatter(
                valid, x="잎 수", y="생중량", color="그룹",
                color_discrete_map={"미생물 미처리구": "#7f8c8d", "미생물 처리구": "#2ecc71"},
                labels={"잎 수": "잎 수 (장)", "생중량": "생중량 (g)"}
            )
            x_line = np.array([x.min(), x.max()])
            y_line = slope * x_line + intercept
            fig_reg.add_trace(go.Scatter(
                x=x_line, y=y_line, mode="lines",
                name=f"예측식: y = {slope:.4f}x + {intercept:.2f} (R²={r2:.3f})",
                line=dict(color="#e74c3c", width=2.5, dash="dash")
            ))
            fig_reg.update_layout(
                height=420,
                margin=dict(l=10, r=10, t=30, b=10),
                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0)
            )
            set_fig_font(fig_reg)
            st.plotly_chart(fig_reg, use_container_width=True)

# =====================================================================
# 탭 4: 한계점 및 결론
# =====================================================================
[cite: 3, 4]
with tab4:
    st.markdown("### 📝 최종 결론 및 향후 개선 방향")

    c_left, c_right = st.columns(2)
    with c_left:
        st.markdown("""
        <div class="step-card">
            <h4>✅ 이번 실험의 핵심 결론</h4>
            <ul>
                <li><b>미생물 처리 효과 미확인:</b> 미처리구(14.86g)와 처리구(14.64g)의 평균 생중량 차이가 없었으며(p=0.84), 길이·잎 수 모두 통계적으로 유의한 차이가 없었습니다.</li>
                <li><b>잎 수의 중요성 발견:</b> 전체 66개체 분석 결과, 생중량과 가장 높은 상관관계를 보인 항목은 <b>잎 수(r = 0.59)</b>였습니다.</li>
                <li><b>단순 예측 모델 도출:</b> <i>예측 생중량(g) = 0.1145 × 잎 수 + 7.07</i> (설명력 R² = 0.352)</li>
            </ul>
        </div>
        """, unsafe_allow_html=True)

    with c_right:
        st.markdown("""
        <div class="step-card">
            <h4>⚠️ 실험의 한계점 및 향후 제언</h4>
            <ul>
                <li><b>물 온도 통제 한계:</b> 두 그룹의 다른 조건은 같았으나 평균 물 온도가 약 2.6℃(미처리 23.7℃ vs 처리 21.1℃) 달라 순수 미생물 효과만 분리하기 어려웠습니다.</li>
                <li><b>개체별 위치 정보 부재:</b> 스마트팜 내 포트 위치(광량 차이 등)와 초기 생장 크기 기록이 누락되어 개체 간 편차 원인을 완벽히 통제하지 못했습니다.</li>
                <li><b>개선 방향:</b> 다음 재배에서는 물 온도 등 모든 환경 변수를 동일하게 통제하고, 개체별 초기 크기와 재배 위치 좌표를 함께 기록할 필요가 있습니다.</li>
            </ul>
        </div>
        """, unsafe_allow_html=True)
