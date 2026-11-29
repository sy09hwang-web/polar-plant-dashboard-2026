import io
import os
import numpy as np
import pandas as pd
import streamlit as st
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots

# ─────────────────────────────────────────────
# 페이지 설정 및 한글 폰트 CSS
# ─────────────────────────────────────────────
st.set_page_config(page_title="생육·환경 데이터 분석 대시보드", page_icon="🌱", layout="wide")

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Noto+Sans+KR:wght@400;500;700&display=swap');
html, body, [class*="css"] {
   font-family: 'Noto Sans KR', 'Malgun Gothic', sans-serif;
}
</style>
""", unsafe_allow_html=True)

# ─────────────────────────────────────────────
# 열 이름 표준화 함수 (water_temp, co2 및 단위 포함 컬럼 대응)
# ─────────────────────────────────────────────
def std_cols(df):
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    rename = {}
    for c in df.columns:
        k = c.lower().replace(" ", "").replace("_", "")
        if k in ("time", "categories", "시간", "날짜", "datetime", "date"):
            rename[c] = "time"
        elif k in ("temperature", "온도", "기온") and "water" not in k and "수" not in k:
            rename[c] = "temperature"
        elif k in ("humidity", "습도"):
            rename[c] = "humidity"
        elif k == "ph":
            rename[c] = "ph"
        elif k == "ec":
            rename[c] = "ec"
        elif k in ("watertemp", "수온", "양액온도"):
            rename[c] = "water_temp"
        elif k in ("co2", "이산화탄소"):
            rename[c] = "co2"
        elif "생중량" in k:
            rename[c] = "생중량"
        elif "잎" in k:
            rename[c] = "잎 수"
        elif "지상부" in k and "길이" in k:
            rename[c] = "지상부 길이"
        elif "지하부" in k and "길이" in k:
            rename[c] = "지하부 길이"
        elif "지상부" in k and ("질량" in k or "무게" in k):
            rename[c] = "지상부 질량"
        elif "지하부" in k and ("질량" in k or "무게" in k):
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
                errors="coerce"
            )
            if num.notna().mean() >= 0.5:
                df[c] = num

    if "생중량" not in df.columns and {"지상부 질량", "지하부 질량"} <= set(df.columns):
        df["생중량"] = df["지상부 질량"] + df["지하부 질량"]

    if "time" in df.columns:
        t = df["time"].astype(str).str.strip()
        parsed = pd.to_datetime(t, errors="coerce", format="mixed")
        bad = parsed.isna() & t.str.match(r"^\d{8}_\d{1,2}\$")
        if bad.any():
            parts = t[bad].str.split("_", expand=True)
            parsed[bad] = pd.to_datetime(parts[0], format="%Y%m%d") + \
                          pd.to_timedelta(parts[1].astype(int), unit="h")
        df["time"] = parsed
    return df

# ─────────────────────────────────────────────
# CSV 읽기 함수 (utf-8-sig → cp949 폴백)
# ─────────────────────────────────────────────
def read_csv_file(file):
    if file is None:
        return pd.DataFrame()
    data = file.getvalue()
    for enc in ("utf-8-sig", "cp949"):
        try:
            return pd.read_csv(io.BytesIO(data), encoding=enc)
        except Exception:
            pass
    return pd.DataFrame()

# ─────────────────────────────────────────────
# 그룹/학교명 자동 추출
# ─────────────────────────────────────────────
def extract_group_name(filename, fallback="그룹"):
    if not filename:
        return fallback
    base = os.path.basename(filename).rsplit(".", 1)[0]
    parts = base.replace("_", " ").replace("-", " ").split()
    return parts[0] if parts else fallback

# ─────────────────────────────────────────────
# 공통: Plotly 폰트 설정 헬퍼
# ─────────────────────────────────────────────
def set_fig_font(fig):
    fig.update_layout(font=dict(family="Noto Sans KR, Malgun Gothic, Apple SD Gothic Neo, sans-serif"))

ENV_META = {
    "temperature": ("온도 (℃)", "#e67e22"),
    "humidity": ("습도 (%)", "#3498db"),
    "ec": ("EC (mS/cm)", "#2ecc71"),
    "ph": ("pH", "#9b59b6"),
    "water_temp": ("수온 (℃)", "#1abc9c"),
    "co2": ("CO₂ (ppm)", "#34495e"),
}

GROWTH_META = {
    "잎 수": "잎 수 (장)",
    "지상부 길이": "지상부 길이 (mm)",
    "지하부 길이": "지하부 길이 (mm)",
    "생중량": "생중량 (g)",
    "지상부 질량": "지상부 질량 (g)",
    "지하부 질량": "지하부 질량 (g)",
}

# ─────────────────────────────────────────────
# 사이드바: 최대 2쌍(4개) 파일 업로드
# ─────────────────────────────────────────────
st.sidebar.title("📁 CSV 데이터 업로드")
st.sidebar.caption("단일 그룹(2개) 또는 비교 그룹(최대 4개)의 환경·생육 CSV를 업로드하세요.")

with st.sidebar.expander("1️⃣ 기준 그룹 (예: 인천아라고등학교)", expanded=True):
    env_file_1 = st.file_uploader("환경 CSV (그룹 1)", type="csv", key="env1")
    growth_file_1 = st.file_uploader("생육 CSV (그룹 1)", type="csv", key="grow1")

with st.sidebar.expander("2️⃣ 비교 그룹 (예: 익명화 데이터 / 대조군)", expanded=True):
    env_file_2 = st.file_uploader("환경 CSV (그룹 2, 선택)", type="csv", key="env2")
    growth_file_2 = st.file_uploader("생육 CSV (그룹 2, 선택)", type="csv", key="grow2")

if not any([env_file_1, growth_file_1, env_file_2, growth_file_2]):
    st.info("👈 왼쪽 사이드바에서 환경 CSV와 생육 CSV 파일을 업로드해 주세요. (최대 2개 그룹, 4개 파일 동시 분석 지원)")
    st.stop()

# 데이터 로드 및 표준화
groups = {}
raw_pairs = [
    ("그룹 1", env_file_1, growth_file_1),
    ("그룹 2", env_file_2, growth_file_2),
]

for default_lbl, ef, gf in raw_pairs:
    if ef is not None or gf is not None:
        g_name = extract_group_name(ef.name if ef else gf.name, default_lbl)
        if g_name in groups:
            g_name = f"{g_name} ({default_lbl})"
        edf = std_cols(read_csv_file(ef)) if ef is not None else pd.DataFrame()
        gdf = std_cols(read_csv_file(gf)) if gf is not None else pd.DataFrame()
        groups[g_name] = {"env": edf, "growth": gdf}
        st.sidebar.success(f"로드 완료: **{g_name}**")

group_names = list(groups.keys())

# ─────────────────────────────────────────────
# 메인 화면 헤더
# ─────────────────────────────────────────────
title_prefix = " vs ".join(group_names) if len(group_names) > 1 else group_names[0]
st.title(f"🌱 {title_prefix} 생육·환경 분석 대시보드")

tab1, tab2, tab3 = st.tabs(["📊 환경 데이터", "🌿 생육 데이터", "🔗 종합 및 그룹 비교 분석"])

# ─────────────────────────────────────────────
# 탭 1: 환경 데이터
# ─────────────────────────────────────────────
with tab1:
    try:
        sel_env_group = st.selectbox("분석할 그룹 선택 (환경)", group_names, key="sel_env") if len(group_names) > 1 else group_names[0]
        env_df = groups[sel_env_group]["env"]

        if env_df is None or env_df.empty:
            st.info(f"[{sel_env_group}] 환경 CSV가 업로드되지 않았거나 데이터가 없습니다.")
        else:
            if "time" in env_df.columns and env_df["time"].notna().any():
                t_min, t_max = env_df["time"].min(), env_df["time"].max()
                st.caption(f"📅 데이터 기간: {t_min.strftime('%Y-%m-%d %H:%M')} ~ {t_max.strftime('%Y-%m-%d %H:%M')}  |  총 {len(env_df):,}건")

            # 환경 지표 요약 카드 (6개 지표 모두 표시)
            avail_env_keys = [k for k in ENV_META.keys() if k in env_df.columns]
            metric_cols = st.columns(len(avail_env_keys) if avail_env_keys else 4)
            for col, key in zip(metric_cols, avail_env_keys):
                label, _ = ENV_META[key]
                vals = env_df[key].dropna()
                if len(vals) >= 1:
                    col.metric(label, f"{vals.mean():.2f}", help=f"최소: {vals.min():.2f} / 최대: {vals.max():.2f}")
                else:
                    col.metric(label, "데이터 부족")

            st.divider()

            # 환경 시계열 서브플롯
            if avail_env_keys:
                n = len(avail_env_keys)
                fig_env = make_subplots(
                    rows=n, cols=1,
                    subplot_titles=[ENV_META[k][0] for k in avail_env_keys],
                    vertical_spacing=0.05
                )
                for i, col in enumerate(avail_env_keys, 1):
                    label, color = ENV_META[col]
                    plot_df = env_df[["time", col]].dropna().sort_values("time")
                    if len(plot_df) >= 2:
                        fig_env.add_trace(
                            go.Scatter(
                                x=plot_df["time"], y=plot_df[col],
                                mode="lines", name=label,
                                line=dict(color=color, width=1.4)
                            ),
                            row=i, col=1
                        )
                        x_num = (plot_df["time"] - plot_df["time"].min()).dt.total_seconds().values
                        y_vals = plot_df[col].values
                        if x_num[-1] > 0:
                            slope, intercept = np.polyfit(x_num, y_vals, 1)
                            fig_env.add_trace(
                                go.Scatter(
                                    x=plot_df["time"], y=slope * x_num + intercept,
                                    mode="lines", name=f"{label} 추세",
                                    line=dict(dash="dot",
