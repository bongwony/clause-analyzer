"""
KSynt v4 — 한국어 통사 복잡도 분석 (Streamlit)
김정미·정연주·신지영 (2018) C-unit 분석 지침 기반.

v3 → v4: C-unit 분리 기준 재설계
- 명백한 대등(-고/-지만/-거나)만 C-unit 경계로 처리
- -어서/-니까/-어 가지고/-는데는 C-unit 내부 부사절로 처리
- "주절(접속종결)" 라벨 제거, C-unit 종결 형태는 메타데이터로
"""
from __future__ import annotations

import pandas as pd
import streamlit as st
from kiwipiepy import Kiwi

from ksynt_engine import (
    analyze_utterance,
    split_utterances,
    compute_metrics,
)


st.set_page_config(
    page_title="KSynt v4 | 한국어 통사 복잡도 분석",
    page_icon="🌳",
    layout="wide",
)


@st.cache_resource
def load_kiwi() -> Kiwi:
    return Kiwi()


@st.cache_resource
def load_spacy():
    try:
        import spacy
        return spacy.load("ko_core_news_lg")
    except Exception:
        return None


@st.cache_resource
def load_stanza():
    try:
        import stanza
        return stanza.Pipeline(
            "ko", package="kaist",
            processors="tokenize,pos,lemma,depparse",
            verbose=False,
        )
    except Exception:
        return None


# ─────────────────────────────────────────────────────────────────────────────
st.title("🌳 KSynt v4 — 한국어 통사 복잡도 분석")
st.caption(
    "김정미·정연주·신지영 (2018) C-unit 분석 지침 기반. "
    "발화 → C-unit → 절(clause) 3계층 분석. "
    "**v4**: C-unit 분리 기준 재설계 — 명백한 대등(-고/-지만/-거나)만 C-unit 경계, "
    "-어서/-니까/-는데는 C-unit 내부 부사절로 처리."
)

with st.sidebar:
    st.title("⚙️ 설정")

    st.markdown("### C-unit 분리 모드")
    cunit_mode = st.radio(
        "모드",
        ["default", "strict"],
        index=0,
        help=(
            "default (권장): -고/-지만/-거나만 C-unit 경계로. "
            "-어서/-니까/-어 가지고/-는데는 부사절로. "
            "논문 Appendix 2 분석 사례에 가까운 처리.\n\n"
            "strict: 논문 1-B(1) 형식 규칙 그대로 — 위 어미들도 C-unit 경계로 분리."
        ),
    )

    st.markdown("### 의존 파서 (보조 신호)")
    parser_choice = st.radio(
        "백엔드",
        ["사용 안 함", "spaCy (ko_core_news_lg)", "Stanza (Korean-Kaist)"],
        index=0,
    )

    st.markdown("---")
    st.markdown("### 표시 옵션")
    show_per_utterance = st.checkbox("발화별 보기", value=True)
    show_per_cunit = st.checkbox("C-unit별 보기", value=True)
    show_clause_table = st.checkbox("절 단위 표", value=True)
    show_morph_debug = st.checkbox("형태소·어절 디버그", value=False)

    st.markdown("---")
    with st.expander("📖 분석 기준 (논문 기반)"):
        st.markdown(
            """
**C-unit 경계 (default 모드)**
- 종결어미 (EF: -다, -요, -까)
- 명백한 대등연결: -고, -지만, -거나

**C-unit 내부 절 (default 모드)**
- 관형절: ETM (-는, -ㄴ, -ㄹ, -던)
- 명사절: ETN (-기, -음) + EC (-는지, -는가, -나)
- 부사절: -어서, -니까, -어 가지고, -는데, -면, -다가, -면서, -게 등
- 인용절: -다고/-라고/-자고/-냐고, -다는/-라는/-자는/-냐는, JKQ 라고, 직접인용

**절 분리 ✗ (예외)**
- 우언적 구성 (-는 거예요, -을 수 있-, -을 것 같-, -면 안 되- 등)
- 1어절 형용사 관형절 (큰, 빨간); 동사 관형절은 일반 관형절
- 1어절 형용사+게 부사어 (이렇게, 크게, 신나게)
- 접속부사 (그래서, 그런데, 그러다가, 근데)
- 보조용언 (-어 있-, -고 있-, -어 보-, -려고 하- 등)
- 동사 연쇄 (갖고 놀다, 놓고 가다, 들켜 가지고)

**검증 결과 (논문 Appendix 2, 17 C-unit·49 절)**
- v3 strict (이전): 일치율 64.7%, 종속절 -15
- **v4 default: 일치율 64.7%, 종속절 -1, 인용절 5/6, 총 절 +6%**
            """
        )


input_mode = st.radio("입력 방식", ["직접 입력", "파일 업로드 (.txt)"], horizontal=True)

DEFAULT_TEXT = """어두캄캄한 밤에 애들이 집을 잊어버려서 오두막집에 가서 있는데 도깨비방망이랑 있어서
갑자기 쾅쾅 소리가 났는데 도깨비가 누가 가져갔는지 알고 그 집에 가서 쿵쿵한 거예요
형은 이 도깨비방망이로 좋은 집을 만들 수 있겠구나 생각하면서 도깨비방망이를 잡았지요"""

text_input = ""
if input_mode == "직접 입력":
    text_input = st.text_area(
        "발화 입력 (한 줄에 한 발화)",
        value=DEFAULT_TEXT, height=200,
        help="줄바꿈을 발화 경계로 처리. 각 발화는 다시 C-unit으로 분리됩니다.",
    )
else:
    uploaded = st.file_uploader("텍스트 파일 업로드", type=["txt"])
    if uploaded:
        text_input = uploaded.read().decode("utf-8", errors="replace")
        st.text_area("업로드 내용", value=text_input, height=200, disabled=True)

run = st.button("🔍 분석 실행", type="primary", use_container_width=True)


# ─────────────────────────────────────────────────────────────────────────────
if run and text_input.strip():
    kiwi = load_kiwi()

    nlp = None
    if parser_choice.startswith("spaCy"):
        with st.spinner("spaCy 모델 로딩..."):
            nlp = load_spacy()
        if nlp is None:
            st.warning("⚠️ spaCy 한국어 모델 미설치.")
    elif parser_choice.startswith("Stanza"):
        with st.spinner("Stanza 모델 로딩..."):
            nlp = load_stanza()
        if nlp is None:
            st.warning("⚠️ Stanza 모델 로딩 실패.")

    utterances = split_utterances(text_input, kiwi)
    if not utterances:
        st.error("입력에서 발화를 찾을 수 없습니다.")
        st.stop()

    # 분석
    analyses = []
    progress = st.progress(0.0)
    for i, utt in enumerate(utterances, start=1):
        ua = analyze_utterance(i, utt, kiwi, cunit_mode=cunit_mode)
        analyses.append(ua)
        progress.progress(i / len(utterances))
    progress.empty()

    # 의존 파서 보조
    dep_signals_total = {}
    if nlp is not None:
        CLAUSE_DEP_LABELS = {"acl", "acl:relcl", "advcl", "ccomp", "xcomp", "conj", "parataxis"}
        for utt in utterances:
            if parser_choice.startswith("spaCy"):
                doc = nlp(utt)
                for token in doc:
                    if token.dep_ in CLAUSE_DEP_LABELS:
                        dep_signals_total[token.dep_] = dep_signals_total.get(token.dep_, 0) + 1
            else:
                doc = nlp(utt)
                for sent in doc.sentences:
                    for word in sent.words:
                        if word.deprel in CLAUSE_DEP_LABELS:
                            dep_signals_total[word.deprel] = dep_signals_total.get(word.deprel, 0) + 1

    metrics = compute_metrics(analyses)

    # 종합 지표
    st.markdown("## 📊 종합 통사 지표")
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("발화 수", f"{int(metrics['발화 수'])}")
    col2.metric("C-unit 수", f"{int(metrics['C-unit 수'])}")
    col3.metric("총 절 수", f"{int(metrics['총 절 수'])}")
    col4.metric("종속절 비율", f"{metrics['종속절 비율']:.1%}")

    col5, col6, col7, col8 = st.columns(4)
    col5.metric("MLC-e", f"{metrics['MLC-e (C-unit당 어절)']:.2f}")
    col6.metric("MLC-w", f"{metrics['MLC-w (C-unit당 낱말)']:.2f}")
    col7.metric("C-unit당 종속절", f"{metrics['C-unit당 종속절수']:.2f}")
    col8.metric("C-unit당 총 절", f"{metrics['C-unit당 총 절수']:.2f}")

    # 절 유형별 (논문 Table 2 형식)
    st.markdown("### 절 유형별 (논문 Table 2 형식)")
    col_a, col_b, col_c, col_d, col_e = st.columns(5)
    col_a.metric("주절", f"{int(metrics['주절 수'])}")
    col_b.metric("관형절", f"{int(metrics['관형절 수'])}",
                 f"{metrics['C-unit당 관형절수']:.2f}/C-unit")
    col_c.metric("부사절", f"{int(metrics['부사절 수'])}",
                 f"{metrics['C-unit당 부사절수']:.2f}/C-unit")
    col_d.metric("명사절", f"{int(metrics['명사절 수'])}",
                 f"{metrics['C-unit당 명사절수']:.2f}/C-unit")
    col_e.metric("인용절", f"{int(metrics['인용절 수'])}",
                 f"{metrics['C-unit당 인용절수']:.2f}/C-unit")

    with st.expander("📋 전체 지표 표 (CSV 다운로드 가능)"):
        rows = [(k, v) for k, v in metrics.items()]
        df = pd.DataFrame(rows, columns=["지표", "값"])
        def fmt(row):
            v = row["값"]
            if isinstance(v, float):
                return f"{v:.2%}" if "비율" in row["지표"] else f"{v:.3f}"
            return str(v)
        df["표시값"] = df.apply(fmt, axis=1)
        st.dataframe(df[["지표", "표시값"]], hide_index=True, use_container_width=True)
        st.download_button(
            "📥 CSV 다운로드",
            df.to_csv(index=False).encode("utf-8-sig"),
            "ksynt_v4_metrics.csv", "text/csv",
        )

    # 의존 파서 비교
    if dep_signals_total:
        st.markdown("## 🔬 의존 파서 보조 신호")
        col_x, col_y = st.columns(2)
        with col_x:
            st.markdown("**KSynt 어미 태그 기반**")
            ks = pd.DataFrame([
                {"유형": "관형절", "수": metrics["관형절 수"]},
                {"유형": "부사절", "수": metrics["부사절 수"]},
                {"유형": "명사절", "수": metrics["명사절 수"]},
                {"유형": "인용절", "수": metrics["인용절 수"]},
                {"유형": "주절", "수": metrics["주절 수"]},
            ])
            st.dataframe(ks, hide_index=True, use_container_width=True)
        with col_y:
            st.markdown("**의존 파서 라벨**")
            dep_df = pd.DataFrame(sorted(dep_signals_total.items()), columns=["라벨", "수"])
            st.dataframe(dep_df, hide_index=True, use_container_width=True)

    # 발화별
    if show_per_utterance:
        st.markdown("## 📝 발화별 분석")
        rows = []
        for a in analyses:
            n_cl = sum(len(cu.clauses) for cu in a.cunits)
            rows.append({
                "발화#": a.utterance_id,
                "발화": a.text,
                "C-unit": len(a.cunits),
                "절": n_cl,
                "어절": a.eojeol_count,
                "낱말": a.word_count,
                "형태소": a.morph_count,
                "EC": a.ec_count,
                "ETM": a.etm_count,
                "ETN": a.etn_count,
            })
        df_utt = pd.DataFrame(rows)
        st.dataframe(df_utt, hide_index=True, use_container_width=True)
        st.download_button(
            "📥 발화별 CSV",
            df_utt.to_csv(index=False).encode("utf-8-sig"),
            "ksynt_v4_utterances.csv", "text/csv",
        )

    # C-unit별
    if show_per_cunit:
        st.markdown("## 📐 C-unit별 분석")
        rows = []
        for a in analyses:
            for cu in a.cunits:
                term_label = {
                    "EF": "종결어미 (EF)",
                    "EC-coord": f"대등연결 ({cu.terminator_form})",
                    "none": "무종결",
                }.get(cu.terminator_type, cu.terminator_type)
                rows.append({
                    "발화#": a.utterance_id,
                    "C-unit#": cu.cunit_id,
                    "C-unit 텍스트": cu.text,
                    "종결 형태": term_label,
                    "어절": cu.eojeol_count,
                    "낱말": cu.word_count,
                    "형태소": cu.morph_count,
                    "절 수": len(cu.clauses),
                })
        df_cu = pd.DataFrame(rows)
        st.dataframe(df_cu, hide_index=True, use_container_width=True)
        st.download_button(
            "📥 C-unit별 CSV",
            df_cu.to_csv(index=False).encode("utf-8-sig"),
            "ksynt_v4_cunits.csv", "text/csv",
        )

    # 절 단위
    if show_clause_table:
        st.markdown("## 🌿 절 단위 분석")
        rows = []
        for a in analyses:
            for cu in a.cunits:
                for c in cu.clauses:
                    rows.append({
                        "발화#": a.utterance_id,
                        "C-unit#": c.cunit_id,
                        "절#": c.clause_id,
                        "유형": c.clause_type,
                        "유발 어미": c.trigger_form,
                        "어미 태그": c.trigger_tag,
                        "어절": len(c.eojeols),
                        "형태소": len(c.morphs),
                        "절 텍스트": c.text,
                    })
        df_cl = pd.DataFrame(rows)
        if not df_cl.empty:
            colors = {
                "주절": "background-color: #fef3c7",
                "관형절": "background-color: #dbeafe",
                "명사절": "background-color: #e0e7ff",
                "부사절": "background-color: #dcfce7",
                "인용절": "background-color: #fce7f3",
                "인용절(직접)": "background-color: #fce7f3",
                "인용절(관형결합)": "background-color: #fbcfe8",
            }
            def color_row(row):
                color = colors.get(row["유형"], "")
                return [color] * len(row) if color else [""] * len(row)
            st.dataframe(df_cl.style.apply(color_row, axis=1), hide_index=True, use_container_width=True)
            st.download_button(
                "📥 절 단위 CSV",
                df_cl.to_csv(index=False).encode("utf-8-sig"),
                "ksynt_v4_clauses.csv", "text/csv",
            )

    # 형태소 디버그
    if show_morph_debug:
        st.markdown("## 🔍 형태소·어절 디버그")
        rows = []
        for a in analyses:
            eojeols = a.text.split()
            result = kiwi.analyze(a.text, top_n=1)
            if not result:
                continue
            tokens, _ = result[0]
            cursor = 0
            spans = []
            for ej in eojeols:
                idx = a.text.find(ej, cursor)
                spans.append((idx, idx + len(ej)))
                cursor = idx + len(ej)
            ej_morphs = {}
            for tok in tokens:
                for i, (s, e) in enumerate(spans):
                    if s <= tok.start < e:
                        ej_morphs.setdefault(i, []).append(tok)
                        break
            for ej_idx, ej in enumerate(eojeols):
                ms = ej_morphs.get(ej_idx, [])
                rows.append({
                    "발화#": a.utterance_id,
                    "어절#": ej_idx + 1,
                    "어절": ej,
                    "형태소 분석": " + ".join(f"{m.form}/{m.tag}" for m in ms),
                })
        df_dbg = pd.DataFrame(rows)
        st.dataframe(df_dbg, hide_index=True, use_container_width=True)

elif run:
    st.warning("입력이 비어 있습니다.")
else:
    st.info("좌측에서 옵션 설정 후 텍스트를 입력하고 **분석 실행** 버튼을 눌러 주세요.")
    with st.expander("ℹ️ 산출 지표 안내"):
        st.markdown(
            """
**기본 지표**
- 발화 수, C-unit 수
- **MLC-e** (C-unit당 어절수): 논문 Table 2 지표
- **MLC-w** (C-unit당 낱말수, 학교문법 기준)
- MLC-m (C-unit당 형태소수)

**절 지표 (논문 Table 2 대응)**
- C-unit당 관형절수
- C-unit당 부사절수
- C-unit당 명사절수
- C-unit당 인용절수
- C-unit당 종속절수 (= 관형 + 부사 + 명사 + 인용)
- C-unit당 총 절수

> 본 도구는 김정미·정연주·신지영 (2018, *Communication Sciences & Disorders* 23(4))
> 논문의 C-unit 분석 지침을 자동화한 것입니다.
> 자동 분석 결과는 표준 골든 데이터로 검증되지 않은 추정치이므로, 임상 의사결정에는 수동 검토를 병행하세요.

**자동화 한계 (논문 검증 결과)**
- C-unit 수는 골든의 약 2배로 과대 분리되는 경향 (의미적 긴밀성 자동 판정 어려움)
- lenient 모드로 일부 완화 가능
- 케이스 단위 절 수 일치율 64.7% (논문 Appendix 2 기준)
            """
        )
