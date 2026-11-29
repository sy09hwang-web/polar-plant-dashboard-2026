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
        bad = parsed.isna() & t.str.match(r"^\d{8}_\d{1,2}$")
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
                                    line=dict(dash="dot", color="crimson", width=1.5)
                                ),
                                row=i, col=1
                            )
                fig_env.update_layout(height=190 * n + 80, showlegend=False, hovermode="x unified")
                set_fig_font(fig_env)
                st.plotly_chart(fig_env, width="stretch")

            st.divider()

            # 환경 데이터 테이블
            display_cols = ["time"] + avail_env_keys if "time" in env_df.columns else avail_env_keys
            if display_cols:
                st.markdown("**📋 환경 데이터 원본 (최신순)**")
                sort_col = "time" if "time" in display_cols else display_cols[0]
                st.dataframe(env_df[display_cols].sort_values(sort_col, ascending=False), width="stretch")
    except Exception as e:
        st.warning(f"⚠️ 환경 데이터를 표시하는 중 오류가 발생했습니다: {e}")

# ─────────────────────────────────────────────
# 탭 2: 생육 데이터
# ─────────────────────────────────────────────
with tab2:
    try:
        sel_grow_group = st.selectbox("분석할 그룹 선택 (생육)", group_names, key="sel_grow") if len(group_names) > 1 else group_names[0]
        growth_df = groups[sel_grow_group]["growth"]

        if growth_df is None or growth_df.empty:
            st.info(f"[{sel_grow_group}] 생육 CSV가 업로드되지 않았거나 데이터가 없습니다.")
        else:
            if "개체번호" in growth_df.columns and growth_df["개체번호"].notna().any():
                ids = growth_df["개체번호"].dropna()
                st.caption(f"📋 총 개체 수: {len(ids)}개  |  개체번호 범위: {ids.min()} ~ {ids.max()}")

            # 생육 지표 요약 카드 (6개 지표 모두 표시)
            avail_grow_keys = [k for k in GROWTH_META.keys() if k in growth_df.columns]
            mcols = st.columns(len(avail_grow_keys) if avail_grow_keys else 4)
            for col, key in zip(mcols, avail_grow_keys):
                label = GROWTH_META[key]
                vals = growth_df[key].dropna()
                if len(vals) >= 1:
                    col.metric(label, f"{vals.mean():.2f}", help=f"최소: {vals.min():.2f} / 최대: {vals.max():.2f}")
                else:
                    col.metric(label, "데이터 부족")

            st.divider()

            # 개체별 생중량 막대그래프 (상위·하위 3개 강조)
            if "생중량" in growth_df.columns and "개체번호" in growth_df.columns:
                gx = growth_df[["개체번호", "생중량"]].dropna()
                if len(gx) >= 2:
                    gx_sorted = gx.sort_values("생중량", ascending=False).reset_index(drop=True)
                    top3 = set(gx_sorted.head(3)["개체번호"].values)
                    bottom3 = set(gx_sorted.tail(3)["개체번호"].values)
                    colors = [
                        "#2ecc71" if oid in top3 else ("#e74c3c" if oid in bottom3 else "#95a5a6")
                        for oid in gx_sorted["개체번호"]
                    ]
                    fig_bar = go.Figure(go.Bar(
                        x=gx_sorted["개체번호"].astype(str),
                        y=gx_sorted["생중량"],
                        marker_color=colors,
                        text=gx_sorted["생중량"].round(2),
                        textposition="outside"
                    ))
                    fig_bar.update_layout(
                        title=f"[{sel_grow_group}] 개체별 생중량 순위 (초록: 상위 3, 빨강: 하위 3)",
                        xaxis_title="개체번호",
                        yaxis_title="생중량 (g)",
                        height=430
                    )
                    set_fig_font(fig_bar)
                    st.plotly_chart(fig_bar, width="stretch")

            st.divider()

            # 산점도 분석 (3열 배치)
            scatter_pairs = [
                ("잎 수", "생중량", "잎 수 vs 생중량"),
                ("지상부 길이", "생중량", "지상부 길이 vs 생중량"),
                ("지상부 질량", "지하부 질량", "지상부 질량 vs 지하부 질량"),
            ]
            sc_cols = st.columns(3)
            for sc_col, (xkey, ykey, title) in zip(sc_cols, scatter_pairs):
                with sc_col:
                    if xkey in growth_df.columns and ykey in growth_df.columns:
                        gxy = growth_df[[xkey, ykey]].dropna()
                        if len(gxy) >= 2:
                            x_v, y_v = gxy[xkey].values, gxy[ykey].values
                            slope, intercept = np.polyfit(x_v, y_v, 1)
                            r = np.corrcoef(x_v, y_v)[0, 1]
                            fig_sc = go.Figure()
                            fig_sc.add_trace(go.Scatter(
                                x=x_v, y=y_v, mode="markers",
                                marker=dict(size=8, color="steelblue", opacity=0.75), name="개체"
                            ))
                            x_line = np.array([x_v.min(), x_v.max()])
                            fig_sc.add_trace(go.Scatter(
                                x=x_line, y=slope * x_line + intercept, mode="lines",
                                name=f"추세 (r={r:.2f})", line=dict(color="orange", dash="dot", width=2)
                            ))
                            fig_sc.update_layout(
                                title=f"{title} (r={r:.2f})",
                                xaxis_title=GROWTH_META.get(xkey, xkey),
                                yaxis_title=GROWTH_META.get(ykey, ykey),
                                height=350, showlegend=False
                            )
                            set_fig_font(fig_sc)
                            st.plotly_chart(fig_sc, width="stretch")

            st.divider()

            # 생중량 상위/하위 개체 테이블
            if "생중량" in growth_df.columns and "개체번호" in growth_df.columns:
                gx2 = growth_df[["개체번호"] + avail_grow_keys].dropna(subset=["생중량"]).sort_values("생중량", ascending=False)
                if len(gx2) >= 2:
                    c1, c2 = st.columns(2)
                    with c1:
                        st.markdown("**🏆 생중량 상위 5개체**")
                        st.dataframe(gx2.head(5), width="stretch", hide_index=True)
                    with c2:
                        st.markdown("**🔻 생중량 하위 5개체**")
                        st.dataframe(gx2.tail(5).sort_values("생중량"), width="stretch", hide_index=True)

            st.divider()

            # 전체 생육 데이터 테이블 & 다운로드
            grow_display = [c for c in growth_df.columns if c != "time"]
            if grow_display:
                st.markdown("**📋 전체 생육 데이터**")
                sort_g = "개체번호" if "개체번호" in grow_display else grow_display[0]
                st.dataframe(growth_df[grow_display].sort_values(sort_g), width="stretch", hide_index=True)

            csv_out = growth_df.to_csv(index=False).encode("utf-8-sig")
            st.download_button(
                label=f"📥 [{sel_grow_group}] 표준화 생육 데이터 CSV 다운로드",
                data=csv_out,
                file_name=f"{sel_grow_group}_생육데이터.csv",
                mime="text/csv"
            )
    except Exception as e:
        st.warning(f"⚠️ 생육 데이터를 표시하는 중 오류가 발생했습니다: {e}")

# ─────────────────────────────────────────────
# 탭 3: 종합 및 그룹 비교 분석
# ─────────────────────────────────────────────
with tab3:
    try:
        st.markdown("### 🔗 환경·생육 종합 및 그룹 간 비교 분석")

        # 1. 환경 데이터 일별 추이 (단일 또는 다중 그룹 겹쳐 그리기)
        env_groups = {g: d["env"] for g, d in groups.items() if d["env"] is not None and not d["env"].empty and "time" in d["env"].columns}
        if env_groups:
            st.markdown("#### 1) 일별 평균 환경 변화 비교")
            all_env_keys = [k for k in ENV_META.keys() if any(k in df.columns for df in env_groups.values())]
            if all_env_keys:
                rows_n = (len(all_env_keys) + 1) // 2
                fig_daily = make_subplots(
                    rows=rows_n, cols=2,
                    subplot_titles=[ENV_META[k][0] for k in all_env_keys],
                    vertical_spacing=0.1
                )
                palette = ["#1f77b4", "#ff7f0e", "#2ca02c", "#d62728"]
                for g_idx, (g_name, edf) in enumerate(env_groups.items()):
                    ets = edf.copy()
                    ets["date"] = pd.to_datetime(ets["time"].dt.date)
                    for idx, key in enumerate(all_env_keys):
                        if key in ets.columns:
                            daily = ets.groupby("date")[key].mean().reset_index()
                            r, c = idx // 2 + 1, idx % 2 + 1
                            fig_daily.add_trace(
                                go.Scatter(
                                    x=daily["date"], y=daily[key],
                                    mode="lines+markers", name=g_name,
                                    legendgroup=g_name, showlegend=(idx == 0),
                                    line=dict(color=palette[g_idx % len(palette)], width=2),
                                    marker=dict(size=4)
                                ),
                                row=r, col=c
                            )
                fig_daily.update_layout(height=260 * rows_n + 60, hovermode="x unified")
                set_fig_font(fig_daily)
                st.plotly_chart(fig_daily, width="stretch")

        st.divider()

        # 2. 생육 결과 분포 비교 (박스플롯 및 요약 통계)
        grow_groups = {g: d["growth"] for g, d in groups.items() if d["growth"] is not None and not d["growth"].empty}
        if grow_groups:
            st.markdown("#### 2) 생육 지표 요약 통계 및 분포 비교")
            combined_growth = []
            for g_name, gdf in grow_groups.items():
                tmp = gdf.copy()
                tmp["그룹"] = g_name
                combined_growth.append(tmp)
            comb_df = pd.concat(combined_growth, ignore_index=True)

            avail_g_keys = [k for k in GROWTH_META.keys() if k in comb_df.columns]
            if len(grow_groups) > 1 and avail_g_keys:
                box_cols = st.columns(3)
                for idx, key in enumerate(avail_g_keys):
                    with box_cols[idx % 3]:
                        fig_box = px.box(
                            comb_df, x="그룹", y=key, color="그룹", points="all",
                            title=f"{GROWTH_META[key]} 비교"
                        )
                        fig_box.update_layout(height=340, showlegend=False, xaxis_title="")
                        set_fig_font(fig_box)
                        st.plotly_chart(fig_box, width="stretch")

            # 그룹별 요약 통계 테이블
            for g_name, gdf in grow_groups.items():
                stats_cols = [c for c in GROWTH_META.keys() if c in gdf.columns]
                if stats_cols:
                    summary = gdf[stats_cols].describe().round(2)
                    summary.index = ["개수", "평균", "표준편차", "최소", "25%", "50%", "75%", "최대"]
                    st.markdown(f"**📊 [{g_name}] 생육 지표 요약 통계**")
                    st.dataframe(summary, width="stretch")

            st.divider()

            # 3. 생육 지표 간 상관계수 히트맵
            st.markdown("#### 3) 생육 지표 간 상관계수 행렬")
            hm_cols = st.columns(len(grow_groups))
            for hcol, (g_name, gdf) in zip(hm_cols, grow_groups.items()):
                with hcol:
                    corr_keys = [c for c in GROWTH_META.keys() if c in gdf.columns]
                    if len(corr_keys) >= 2:
                        corr_df = gdf[corr_keys].dropna().corr().round(2)
                        fig_hm = px.imshow(
                            corr_df, text_auto=True, color_continuous_scale="RdBu_r",
                            zmin=-1, zmax=1, title=f"[{g_name}] 상관계수"
                        )
                        fig_hm.update_layout(height=400)
                        set_fig_font(fig_hm)
                        st.plotly_chart(fig_hm, width="stretch")

        st.info("💡 **분석 가이드**\n"
                "- **그룹 비교**: 두 그룹의 환경 CSV(예: 인천아라고등학교 vs 익명화)를 모두 올리면 **EC, pH, 수온(water_temp), CO₂** 차이를 일별 그래프로 한눈에 대조할 수 있습니다.\n"
                "- **생육 상관성**: 생중량과 가장 높은 양의 상관관계를 보이는 지표(잎 수, 지상부 질량, 지하부 질량 등)를 상관계수 히트맵에서 확인해 보세요.")
    except Exception as e:
        st.warning(f"⚠️ 종합 분석을 표시하는 중 오류가 발생했습니다: {e}")
