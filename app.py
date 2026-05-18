"""
건설안전기술사 목차 분석 프로그램
- 3개 교재(서브노트, 인천, 한일) 목차에서 키워드로 유사 항목 검색
- 실행: streamlit run app.py
- 데이터 준비: 먼저 python extract_pdf.py 를 실행해 data/toc_data.xlsx 생성
"""

import os
import re

import numpy as np
import pandas as pd
import streamlit as st
import streamlit_authenticator as stauth
import yaml
from yaml.loader import SafeLoader
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

DATA_PATH = os.path.join(os.path.dirname(__file__), "data", "toc_data.xlsx")
REQUIRED_COLUMNS = ["교재", "파트", "챕터", "문제번호", "제목", "내용"]
BOOK_COLORS = {"서브노트": "#1976D2", "인천": "#388E3C", "한일": "#F57C00"}
BOOK_EMOJI  = {"서브노트": "📘", "인천": "📗", "한일": "📙"}


# ── 인증 설정 로딩 ────────────────────────────────────────────────────────────

@st.cache_data(ttl=300)
def get_auth_config():
    """Streamlit Cloud secrets → 로컬 config.yaml 순으로 인증 설정 로드."""
    try:
        if "credentials" in st.secrets and "cookie" in st.secrets:
            credentials = {"usernames": {}}
            for uname, info in st.secrets["credentials"]["usernames"].items():
                credentials["usernames"][uname] = {
                    "name": info["name"],
                    "email": info.get("email", ""),
                    "password": info["password"],
                }
            return {
                "credentials": credentials,
                "cookie": {
                    "name": st.secrets["cookie"]["name"],
                    "key": st.secrets["cookie"]["key"],
                    "expiry_days": int(st.secrets["cookie"]["expiry_days"]),
                },
            }
    except Exception:
        pass

    if os.path.exists("config.yaml"):
        with open("config.yaml", encoding="utf-8-sig") as f:
            return yaml.load(f, Loader=SafeLoader)

    return None


st.set_page_config(
    page_title="목차 분석 프로그램",
    page_icon="📚",
    layout="wide",
)


# ── 데이터 로드 ──────────────────────────────────────────────────────────────

@st.cache_data(show_spinner="데이터 로딩 중...")
def load_data(_mtime: float | None = None) -> pd.DataFrame:
    if not os.path.exists(DATA_PATH):
        return pd.DataFrame()

    df = pd.read_excel(DATA_PATH)
    missing = [col for col in REQUIRED_COLUMNS if col not in df.columns]
    if missing:
        st.error(f"데이터 파일에 필요한 컬럼이 없습니다: {', '.join(missing)}")
        return pd.DataFrame()

    for col in ["교재", "파트", "챕터", "제목", "내용"]:
        df[col] = df[col].fillna("").astype(str).str.strip()

    df["문제번호"] = pd.to_numeric(df["문제번호"], errors="coerce")
    df = df.dropna(subset=["문제번호"])
    df["문제번호"] = df["문제번호"].astype(int)
    df["내용"] = df["내용"].where(df["내용"].ne(""), df["제목"])
    df = df[df["제목"].map(is_valid_title)].copy()
    df["검색텍스트"] = df["제목"].fillna("") + " " + df["내용"].fillna("")
    return df


@st.cache_resource(show_spinner="TF-IDF 인덱스 구축 중...")
def build_tfidf(df: pd.DataFrame):
    texts = df["검색텍스트"].tolist()
    vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 3), min_df=1)
    matrix = vec.fit_transform(texts)
    return vec, matrix


# ── 검색 ─────────────────────────────────────────────────────────────────────

def search_keyword(df: pd.DataFrame, keyword: str) -> pd.DataFrame:
    """단순 키워드 포함 검색 (대소문자 무시)."""
    mask = df["검색텍스트"].str.contains(keyword, case=False, na=False, regex=False)
    return df[mask].copy()


def search_similar(
    df: pd.DataFrame,
    vec: TfidfVectorizer,
    matrix,
    query: str,
    top_n: int = 50,
    threshold: float = 0.10,
) -> list[tuple[int, float]]:
    """TF-IDF 코사인 유사도 기반 검색."""
    q_vec = vec.transform([query])
    sims = cosine_similarity(q_vec, matrix).flatten()
    top_idx = np.argsort(sims)[::-1]
    results = []
    for i in top_idx:
        if sims[i] >= threshold:
            results.append((int(i), round(float(sims[i]) * 100, 1)))
        if len(results) >= top_n:
            break
    return results


# ── UI 헬퍼 ──────────────────────────────────────────────────────────────────

def highlight(text: str, keyword: str) -> str:
    if not keyword or not text:
        return text
    escaped = re.escape(keyword)
    return re.sub(
        f"({escaped})",
        r'<mark style="background:#FFF176;padding:0 2px;border-radius:3px">\1</mark>',
        str(text),
        flags=re.IGNORECASE,
    )


def is_valid_title(title: str) -> bool:
    title = str(title).strip()
    if not title:
        return False
    if re.fullmatch(r"\d+|\d+\s*번", title):
        return False
    return bool(re.search(r"[가-힣A-Za-z]", title))


def render_card(row: pd.Series, keyword: str = "", score: float | None = None):
    book = row["교재"]
    color = BOOK_COLORS.get(book, "#666")
    emoji = BOOK_EMOJI.get(book, "📄")

    badge = f'<span style="background:{color};color:#fff;padding:2px 8px;border-radius:4px;font-size:0.8em">{emoji} {book}</span>'
    score_badge = (
        f'<span style="background:#eee;padding:2px 8px;border-radius:4px;font-size:0.8em;margin-left:6px">유사도 {score}%</span>'
        if score is not None else ""
    )
    header_line = f"{badge}{score_badge}"

    title_hl = highlight(str(row["제목"]), keyword)
    content_hl = highlight(str(row["내용"]), keyword)
    part = str(row["파트"]).strip()
    chapter = str(row["챕터"]).strip()
    part_str = f"**파트**: {part}" if part else ""
    chapter_str = f"**챕터**: {chapter}" if chapter else ""
    meta = "  |  ".join(filter(None, [part_str, chapter_str]))

    label = f"{emoji} [{book}] #{row['문제번호']}  {str(row['제목'])[:60]}"
    if score is not None:
        label += f"  (유사도 {score}%)"

    with st.expander(label):
        st.markdown(header_line, unsafe_allow_html=True)
        if meta:
            st.markdown(meta)
        st.markdown(f"**문제번호**: {row['문제번호']}")
        st.markdown("---")
        st.markdown(
            f'<div style="line-height:1.7">{content_hl}</div>',
            unsafe_allow_html=True,
        )


# ── 메인 앱 ──────────────────────────────────────────────────────────────────

def main():
    # ── 인증 ──────────────────────────────────────────────────────────────────
    auth_config = get_auth_config()

    if auth_config is None:
        st.error("⚠️ 인증 설정 파일(config.yaml)이 없습니다.")
        st.stop()

    authenticator = stauth.Authenticate(
        auth_config["credentials"],
        auth_config["cookie"]["name"],
        auth_config["cookie"]["key"],
        auth_config["cookie"]["expiry_days"],
    )

    authenticator.login(location="main", fields={
        "Form name": "건설안전기술사 목차 분석 — 로그인",
        "Username": "아이디",
        "Password": "비밀번호",
        "Login": "로그인",
    })

    status = st.session_state.get("authentication_status")

    if status is False:
        st.error("아이디 또는 비밀번호가 올바르지 않습니다.")
        st.stop()
    elif status is None:
        st.stop()

    # ── 로그인 성공 ────────────────────────────────────────────────────────────
    with st.sidebar:
        username = st.session_state.get("username", "")
        st.caption(f"로그인: **{username}**")
        authenticator.logout("로그아웃")

    st.title("📚 건설안전기술사 목차 분석 프로그램")

    data_mtime = os.path.getmtime(DATA_PATH) if os.path.exists(DATA_PATH) else None
    df = load_data(data_mtime)

    if df.empty:
        st.error(
            "데이터 파일(`data/toc_data.xlsx`)이 없습니다.  \n"
            "먼저 터미널에서 `python extract_pdf.py`를 실행해 데이터를 생성하세요."
        )
        st.stop()

    vec, matrix = build_tfidf(df)

    # ── 사이드바 필터 ─────────────────────────────────────────────────
    with st.sidebar:
        st.header("🔧 검색 설정")

        search_mode = st.radio(
            "검색 방식",
            ["키워드 포함 검색", "유사도 검색 (TF-IDF)"],
            help="키워드 포함: 단어가 직접 들어간 항목만 / 유사도: 의미적으로 가까운 항목 포함",
        )

        book_filter = st.multiselect(
            "교재 필터",
            ["서브노트", "인천", "한일"],
            default=["서브노트", "인천", "한일"],
        )

        if search_mode == "유사도 검색 (TF-IDF)":
            threshold = st.slider("최소 유사도 (%)", min_value=5, max_value=80,
                                  value=15, step=5) / 100
            top_n = st.slider("최대 결과 수", min_value=10, max_value=100,
                              value=30, step=10)
        else:
            threshold = 0.0
            top_n = 200

        st.markdown("---")
        st.caption(
            f"총 데이터: **{len(df):,}**개  \n"
            + "  |  ".join(
                f"{b}: {len(df[df['교재']==b]):,}" for b in ["서브노트", "인천", "한일"]
            )
        )

    # ── 검색창 ───────────────────────────────────────────────────────
    keyword = st.text_input(
        "🔍 검색 키워드",
        placeholder="예: 비계, 흙막이, 산소결핍, 안전관리계획",
    )

    if not keyword:
        st.info("검색어를 입력하면 3개 교재에서 관련 목차 항목을 찾아드립니다.")
        return

    # ── 검색 실행 ────────────────────────────────────────────────────
    if search_mode == "키워드 포함 검색":
        result_df = search_keyword(df, keyword)
        result_df = result_df[result_df["교재"].isin(book_filter)]
        scores = {i: None for i in result_df.index}
    else:
        sim_results = search_similar(df, vec, matrix, keyword,
                                     top_n=top_n, threshold=threshold)
        indices = [i for i, _ in sim_results if df.iloc[i]["교재"] in book_filter]
        score_map = {i: s for i, s in sim_results}
        result_df = df.iloc[indices].copy()
        scores = {i: score_map[i] for i in indices}

    # ── 결과 표시 ────────────────────────────────────────────────────
    st.markdown(f"### 검색 결과: **{len(result_df)}**개")

    if result_df.empty:
        st.warning("검색 결과가 없습니다. 다른 키워드나 낮은 유사도 임계값을 시도해보세요.")
        return

    # 교재별 탭
    tabs = st.tabs([
        f"{BOOK_EMOJI.get(b, '')} {b} ({len(result_df[result_df['교재']==b])})"
        for b in ["서브노트", "인천", "한일"]
        if b in book_filter
    ])

    for tab, book in zip(tabs, [b for b in ["서브노트", "인천", "한일"] if b in book_filter]):
        with tab:
            book_df = result_df[result_df["교재"] == book]
            if book_df.empty:
                st.info(f"{book} 교재에서 결과가 없습니다.")
                continue
            for idx, row in book_df.iterrows():
                render_card(row, keyword=keyword, score=scores.get(idx))


if __name__ == "__main__":
    main()
