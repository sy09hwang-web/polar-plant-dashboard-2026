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
st.set_page_config(
    page_title="우리 학교 극지식물 개체별 생육 차이 분석",
    page_icon="🌱",
    layout="wide"
)

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Noto+Sans+KR&display=swap');
html, body, [class*="css"] {
   font-family: 'Noto Sans KR', 'Malgun Gothic', sans-serif;
}
.metric-card {
    background-color: #f8f9fa;
    border: 1px solid #e9ecef;
    padding: 15px;
    border-radius: 10px;
    text-align: center;
}
</style>
""", unsafe_allow_html=True)

# ─────────────────────────────────────────────
# 열 이름 표준화 함수
# ─────────────────────────────────────────────
def std_cols(df):
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    rename = {}
    for c in df.columns:
        k = c.lower().replace(" ", "")
        if k in ("time", "categories", "시간", "날짜", "datetime", "date"):
            rename[c] = "time"
        elif k in ("temperature", "온도"):
            rename[c] = "temperature"
        elif k in ("humidity", "습도"):
            rename[c] = "humidity"
        elif k == "ph":
            rename[c] = "ph"
        elif k == "ec":
            rename[c] = "ec"
        elif "수온" in k or "watertemp" in k:
            rename[c] = "수온"
        elif "co2" in k or "이산화탄소" in k:
            rename[c] = "CO2"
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
                df[c].astype(str).str.replace(",", "").
                str.extract(r"(-?\d+\.?\d*)")[0],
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
# 파일 읽기 함수 (CSV 및 Excel 완벽 호환)
# ─────────────────────────────────────────────
def read_data_file(file):
    name = file.name.lower()
    data = file.getvalue()
    try:
        if name.endswith('.xlsx') or name.endswith('.xls'):
            try:
                return pd.read_excel(io.BytesIO(data))
            except Exception:
                pass
        for enc in ("utf-8-sig", "cp949"):
            try:
                return pd.read_csv(io.BytesIO(data), encoding=enc)
            except Exception:
                pass
    except Exception as e:
        st.error(f"파일을 읽는 중 오류가 발생했습니다: {e}")
    return pd.DataFrame()

def set_fig_font(fig):
    fig.update_layout(font=dict(family="Malgun Gothic, Apple SD Gothic Neo, sans-serif"))

# ─────────────────────────────────────────────
# 사이드바: 4개 파일 업로드
# ─────────────────────────────────────────────
st.sidebar.title("📁 실험 데이터 업로드 (총 4개)")
st.sidebar.markdown("미생물 미처리구와 처리구의 **환경 및 생육 데이터**를 각각 업로드해주세요.")

st.sidebar.markdown("---")
st.sidebar.subheader("🌱 미생물 미처리구")
unt_env_file = st.sidebar.file_uploader("미처리구 환경 데이터", type=["csv", "xlsx", "xls"], key="unt_env")
unt_growth_file = st.sidebar.file_uploader("미처리구 생육 결과 데이터", type=["csv", "xlsx", "xls"], key="unt_growth")

st.sidebar.markdown("---")
st.sidebar.subheader("🌿 미생물 처리구")
tr_env_file = st.sidebar.file_uploader("처리구 환경 데이터", type=["csv", "xlsx", "xls"], key="tr_env")
tr_growth_file = st.sidebar.file_uploader("처리구 생육 결과 데이터", type=["csv", "xlsx", "xls"], key="tr_growth")

if not (unt_env_file and unt_growth_file and tr_env_file and tr_growth_file):
    st.title("🌱 우리 학교 극지식물 개체별 생육 차이 분석")
    st.info("👈 왼쪽 사이드바에서 **미생물 미처리구(환경·생육)**와 **미생물 처리구(환경·생육)** 파일 총 4개를 모두 업로드해 주세요.")
    st.stop()

unt_env_df = std_cols(read_data_file(unt_env_file))
unt_growth_df = std_cols(read_data_file(unt_growth_file))
tr_env_df = std_cols(read_data_file(tr_env_file))
tr_growth_df = std_cols(read_data_file(tr_growth_file))

# ─────────────────────────────────────────────
# 메인 제목
# ─────────────────────────────────────────────
st.title("🌱 우리 학교 극지식물 개체별 생육 차이 분석")
st.caption("인천아라고등학교 극지식물 재배 실험 결과 발표용 대시보드")

# ─────────────────────────────────────────────
# 탭 구성
# ─────────────────────────────────────────────
tab1, tab2, tab3 = st.tabs(["📊 핵심 요약 및 환경 비교", "🌿 미생물 처리 vs 미처리 비교", "📈 개체별 생육 및 예측 분석"])

# 탭 1: 핵심 요약 및 환경 비교
with tab1:
    st.markdown("### 📌 연구 개요 및 핵심 결론")
    st.info(
        "**[연구 목적]** 동일한 스마트팜 환경에서 미생물 처리 여부가 극지식물의 생중량 및 생육에 미치는 영향 분석[cite: 4]\n\n"
        "**[핵심 결론]**\n"
        "- 미생물 처리구(평균 14.64g)와 미처리구(평균 14.86g)의 생중량 차이가 거의 없으며 ($p=0.84$), 통계적 유의성이 없어 **미생물 처리 효과는 이번 실험에서 확인되지 않았습니다**[cite: 4].\n"
        "- 두 그룹 간 환경 조건은 온도·습도·CO₂가 유사했으나, **물 온도**에서 평균 약 2.6℃ 차이(미처리구 약 23.7℃, 처리구 약 21.1℃)가 존재했습니다[cite: 5, 8, 9]."
    )
    
    st.divider()
    st.markdown("### 🌡️ 재배 환경 조건 요약 비교 (평균값)")
    
    env_summary_data = {
        "환경 변수": ["온도 (℃)", "습도 (%)", "EC (mS/cm)", "pH", "물 온도 (℃)", "CO2 (ppm)"],
        "미생물 미처리구": [
            f"{unt_env_df['temperature'].mean():.2f}" if 'temperature' in unt_env_df.columns else "-",
            f"{unt_env_df['humidity'].mean():.2f}" if 'humidity' in unt_env_df.columns else "-",
            f"{unt_env_df['ec'].mean():.3f}" if 'ec' in unt_env_df.columns else "-",
            f"{unt_env_df['ph'].mean():.2f}" if 'ph' in unt_env_df.columns else "-",
            f"{unt_env_df['수온'].mean():.2f}" if '수온' in unt_env_df.columns else "-",
            f"{unt_env_df['CO2'].mean():.1f}" if 'CO2' in unt_env_df.columns else "-",
        ],
        "미생물 처리구": [
            f"{tr_env_df['temperature'].mean():.2f}" if 'temperature' in tr_env_df.columns else "-",
            f"{tr_env_df['humidity'].mean():.2f}" if 'humidity' in tr_env_df.columns else "-",
            f"{tr_env_df['ec'].mean():.3f}" if 'ec' in tr_env_df.columns else "-",
            f"{tr_env_df['ph'].mean():.2f}" if 'ph' in tr_env_df.columns else "-",
            f"{tr_env_df['수온'].mean():.2f}" if '수온' in tr_env_df.columns else "-",
            f"{tr_env_df['CO2'].mean():.1f}" if 'CO2' in tr_env_df.columns else "-",
        ]
    }
    st.dataframe(pd.DataFrame(env_summary_data), use_container_width=True, hide_index=True)

# 탭 2: 미생물 처리 vs 미처리 비교
with tab2:
    st.markdown("### 🌿 그룹별 생육 지표 비교 (미처리구 vs 처리구)")
    
    metrics_to_compare = [
        ("잎 수", "잎 수 (장)"),
        ("지상부 길이", "지상부 길이 (mm)"),
        ("지하부 길이", "지하부 길이 (mm)"),
        ("생중량", "생중량 (g)")
    ]
    
    col1, col2, col3, col4 = st.columns(4)
    cols = [col1, col2, col3, col4]
    
    for idx, (key, label) in enumerate(metrics_to_compare):
        with cols[idx]:
            u_val = unt_growth_df[key].mean() if key in unt_growth_df.columns else 0
            t_val = tr_growth_df[key].mean() if key in tr_growth_df.columns else 0
            diff = t_val - u_val
            st.metric(label, f"미처리: {u_val:.1f}", f"처리: {t_val:.1f} ({diff:+.1f})", delta_color="off")

    st.divider()

    # 상자그림(Box Plot) 비교를 Plotly로 세련되게 시각화
    fig_box = go.Figure()
    for key, label in metrics_to_compare:
        if key in unt_growth_df.columns:
            fig_box.add_trace(go.Box(y=unt_growth_df[key], name=f"미처리 - {label}", marker_color="gray"))
        if key in tr_growth_df.columns:
            fig_box.add_trace(go.Box(y=tr_growth_df[key], name=f"처리 - {label}", marker_color="mediumseagreen"))

    fig_box.update_layout(
        title="항목별 생육 지표 분포 상자그림 (Box Plot)",
        height=450,
        boxmode="group",
        showlegend=True
    )
    set_fig_font(fig_box)
    st.plotly_chart(fig_box, use_container_width=True)

    # 생중량 분포 비교 오버레이 히스토그램
    if "생중량" in unt_growth_df.columns and "생중량" in tr_growth_df.columns:
        fig_hist = go.Figure()
        fig_hist.add_trace(go.Histogram(
            x=unt_growth_df["생중량"], 
            name="미생물 미처리구 (평균 {:.2f}g)".format(unt_growth_df["생중량"].mean()), 
            marker_color="gray", opacity=0.6, nbinsx=10
        ))
        fig_hist.add_trace(go.Histogram(
            x=tr_growth_df["생중량"], 
            name="미생물 처리구 (평균 {:.2f}g)".format(tr_growth_df["생중량"].mean()), 
            marker_color="mediumseagreen", opacity=0.6, nbinsx=10
        ))
        fig_hist.update_layout(
            barmode="overlay", 
            title="그룹별 생중량 빈도 분포 비교[cite: 13]", 
            xaxis_title="생중량 (g)", 
            yaxis_title="개체 수",
            height=400
        )
        set_fig_font(fig_hist)
        st.plotly_chart(fig_hist, use_container_width=True)

# 탭 3: 개체별 생육 및 예측 분석
with tab3:
    st.markdown("### 📈 개체별 생육 상관관계 및 예측 모델")
    
    unt_growth_df['그룹'] = '미생물 미처리구'
    tr_growth_df['그룹'] = '미생물 처리구'
    combined_df = pd.concat([unt_growth_df, tr_growth_df], ignore_index=True)
    
    if "잎 수" in combined_df.columns and "생중량" in combined_df.columns:
        valid_data = combined_df[["잎 수", "생중량", "그룹"]].dropna()
        
        x = valid_data["잎 수"].values
        y = valid_data["생중량"].values
        slope, intercept = np.polyfit(x, y, 1)
        r_corr = np.corrcoef(x, y)[0, 1]
        r2 = r_corr ** 2
        
        fig_sc = px.scatter(
            valid_data, x="잎 수", y="생중량", color="그룹",
            color_discrete_map={"미생물 미처리구": "gray", "미생물 처리구": "mediumseagreen"},
            title=f"잎 수와 생중량의 관계 및 선형회귀선 (상관계수 r = {r_corr:.3f}, R² = {r2:.3f})[cite: 16, 17]",
            labels={"잎 수": "잎 수 (장)", "생중량": "생중량 (g)"}
        )
        
        x_line = np.array([x.min(), x.max()])
        y_line = slope * x_line + intercept
        fig_sc.add_trace(go.Scatter(
            x=x_line, y=y_line, mode="lines",
            name=f"회귀선: y = {slope:.4f}x + {intercept:.4f} (R²={r2:.3f})[cite: 17]",
            line=dict(color="red", dash="dash", width=2.5)
        ))
        
        fig_sc.update_layout(height=500, legend=dict(x=0.02, y=0.98))
        set_fig_font(fig_sc)
        st.plotly_chart(fig_sc, use_container_width=True)
        
        st.success(
            f"💡 **분석 인사이트**: 잎 수와 생중량 사이에는 뚜렷한 양의 상관관계가 나타났으며, "
            f"회귀식($y = {slope:.4f}x + {intercept:.4f}$, $R^2 = {r2:.3f}$)을 통해 확인할 수 있듯 "
            f"생중량을 결정하는 가장 핵심적인 요인은 미생물 처리 여부가 아니라 **잎의 발달 정도(잎 수)**임을 명확히 알 수 있습니다[cite: 4, 16, 17]!"
        )
