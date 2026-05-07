"""
KSynt v3 — 한국어 통사 복잡도 분석 엔진 (논문 정합성 강화 버전)

김정미·정연주·신지영 (2018, *Communication Sciences & Disorders* 23(4))
한국어 분석에 적용 가능한 단위 연구: 학령기 아동의 구어자료를 중심으로

v2 → v3 주요 변경:
1. 인용절 카테고리 신설 (-다고/-라고/-자고/-냐고, -다는/-라는/-자는/-냐는, 하고/라고 표지)
2. '낡-'/'늙-' 1어절 예외 제거 (논문은 동사 관형절로 분석한다고 명시)
3. 명사절 어미 확장 (-는지/-는가/-나)
4. 보조용언 마무리 '하-/그러-' 처리 강화
5. 보조용언 어휘 확장 (-어 보이-, -려고 하-, -고 싶-, -게 하-, -게 만들- 등)
6. '-는데/-어서/-니까' 의미 긴밀성 휴리스틱 (옵션)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from kiwipiepy import Kiwi


# ─────────────────────────────────────────────────────────────────────────────
# 어미 태그
# ─────────────────────────────────────────────────────────────────────────────
SENTENCE_ENDING_TAGS = {"EF"}
CLAUSE_ENDING_TAGS = {"EC", "ETM", "ETN"}
QUOTATIVE_PARTICLE_TAGS = {"JKQ"}  # 인용격 조사 -라고

# ─────────────────────────────────────────────────────────────────────────────
# C-unit 경계 EC (v4: 명백한 대등연결만)
#
# 논문 1-B(1)의 대등연결어미 중 의미적으로 명백한 대등인 것만 자동 C-unit 경계로 처리.
# -어서/-니까/-어 가지고/-는데는 의미 긴밀성이 흔히 있으므로 부사절로 처리하고,
# 사용자가 필요시 후수정으로 C-unit을 추가 분리하는 방식.
# 이는 논문 Appendix 2 분석 사례에서 -어서/-니까 등이 부사절(<d>)로 처리된
# 경우가 많은 것을 반영한 결정임.
# ─────────────────────────────────────────────────────────────────────────────
COORDINATE_EC_FORMS = {
    "고",                  # 대등 (나열·선행사건)
    "지만",                # 대조
    "거나",                # 선택
}

# 부사절로 처리하는 EC (의미 긴밀성 인정)
# 논문 1-B(1)에서는 대등으로 분류되지만 실제 분석 사례에서는 부사절로 자주 처리됨
# 사용자가 결과를 보고 필요시 strict 모드로 전환하면 C-unit 분리 가능
ADVERBIAL_EC_FORMS_FROM_PAPER = {
    "는데", "은데", "ㄴ데",
    "어서", "아서", "여서", "라서",
    "니까", "으니까",
    "어 가지고", "아 가지고", "여 가지고",
}

# ─────────────────────────────────────────────────────────────────────────────
# 명사절 어미 (논문 2-B)
# ETN: -음, -기 (Kiwi는 ETN으로 태깅)
# 그 외: -는지, -는가, -나 (Kiwi는 EC로 태깅 — 별도 검출 필요)
# ─────────────────────────────────────────────────────────────────────────────
NOMINAL_EC_FORMS = {
    "는지", "은지", "ㄴ지",
    "는가", "은가", "ㄴ가",
    "나",  # -나 (단, 다른 -나와 혼동 가능, 명사화 의미만)
}

# ─────────────────────────────────────────────────────────────────────────────
# 인용절 식별 (논문 2-E)
# ─────────────────────────────────────────────────────────────────────────────
# 간접인용 EC (인용 의미 내장, 어말어미 형태)
INDIRECT_QUOT_EC_FORMS = {
    "다고", "라고", "자고", "냐고",
    # 부정 형태
    "ㄴ다고", "는다고",
}

# 인용절+관형절 결합 ETM (논문 2-E(2))
QUOTATIVE_ETM_FORMS = {
    "다는", "라는", "자는", "냐는",
    "ㄴ다는", "는다는",
}

# 인용 표지 (인용격 조사 + 보조사적 '하고')
# 명시적인 인용표지: JKQ로 태깅된 '라고', '하고'(인용표지)
# 단, '하고'는 동사+EC로도 분석되므로 후행 인용동사 검사 필요

# 인용동사 (인용절을 받는 동사들)
QUOTATIVE_VERBS = {
    "하", "그러",
    "말하", "묻", "물어", "외치", "외쳐",
    "생각", "여기", "느끼",
    "쓰", "써", "적", "쓰이",
    "전하", "알리", "이르", "들",  # 들었다 등
    "답", "답하", "대답",
}

# ─────────────────────────────────────────────────────────────────────────────
# 우언적 구성 (논문 2-C(1), 2-D(1) + Appendix 1 [참고 2])
# ─────────────────────────────────────────────────────────────────────────────
# ETM 직후의 우언적 구성 명사+조사/어미 시퀀스
# 형식: 첫 토큰 form + (선택적) 두 번째 토큰 form
PERIPHRASTIC_AFTER_ETM = [
    # -은/는/을 거(이)- (배경/진행)
    ("거", "이"), ("거", "예요"), ("거", "에요"), ("게",),
    # -은/는/을 것 같- (추측)
    ("것", "같"),
    # -을 수 있/없- (능력)
    ("수", "있"), ("수", "없"),
    # -을 줄 알/모르- (능력 — 단, 문맥 의존적이지만 보수적으로 전부 처리)
    ("줄", "알"), ("줄", "모르"),
    # -는 길이- (진행상)
    ("길", "이"),
    # -을 만하- (가치)
    ("만", "하"),
    # -을 뻔하- (임박)
    ("뻔", "하"),
    # -을 텐데, -을 터인데
    ("텐데",), ("터", "이"),
    # -을 수밖에
    ("수밖", "에"),
]

# EC 직후의 우언적 구성 (논문 2-D(1) — '-면 안 되-', '-지 뭐(이)-')
# 형식: EC form (확장형 포함) + 후속 토큰 시퀀스
PERIPHRASTIC_AFTER_EC = [
    # -면 안 되- (불허)
    ("면", "안", "되"), ("으면", "안", "되"),
    # -면 되- (방책)
    ("면", "되"), ("으면", "되"),
    # -지 뭐(이)- (놀람)
    ("지", "뭐"),
    # -면 어때/어떨까 (제안)
    ("면", "어때"), ("면", "어떨까"),
    ("으면", "어때"), ("으면", "어떨까"),
]

# ─────────────────────────────────────────────────────────────────────────────
# 보조용언 (논문 2-A)
# - 어말어미(EC) 직후에 보조용언 동사가 옴
# - 보조용언은 절 분리 ✗
# ─────────────────────────────────────────────────────────────────────────────
# 보조용언 결합형 EC
AUX_LINKING_EC = {"어", "아", "여", "게", "지", "고", "려고", "려"}

# 보조용언 동사 어휘
# 논문 명시: -어 있-, -고 있-, -어 보이-, -려고 하-, -고 싶-, -게 하-, -게 만들-
# 추가: -어 보-(시도), -어 주-(시혜), -어 두-(완료), -어 버리-(완료) 등
AUXILIARY_VERBS = {
    "있", "계시",
    "보", "보이", "버리", "두", "놓",
    "주", "드리",
    "오", "가",
    "싶",
    "하", "되", "만들",
    "가지",       # -어 가지고
    "지",         # -어지- (피동)
    "내",         # -어 내- (성취)
}

# 사태 나열 후 마무리 '하-/그러-' (논문 2-A 추가)
# 예: "옷도 다 찢어지고 손도 다치고 그랬는데"
# 이 '그러-'/'하-'는 보조용언으로 처리 → 절 분리 ✗
WRAPUP_VERBS = {"그러", "그렇", "하"}

# ─────────────────────────────────────────────────────────────────────────────
# 동사 연쇄 (논문 1-B(3))
# 두 동사가 -고로 이어져 한 동작을 나타내는 경우
# ─────────────────────────────────────────────────────────────────────────────
SERIAL_VERB_PAIRS = {
    ("갖", "놀"), ("가지", "놀"),
    ("놓", "가"), ("놓", "오"),
    ("타", "가"), ("타", "오"),
    ("들", "가"), ("들", "오"),
    ("데리", "가"), ("데리", "오"),
    ("들켜", "가지"),
    ("가져", "오"), ("가져", "가"),
    ("뛰", "가"), ("뛰", "오"),
}

# ─────────────────────────────────────────────────────────────────────────────
# 접속부사 '그러-+부사형 어미' (논문 2-D(3))
# ─────────────────────────────────────────────────────────────────────────────
CONNECTIVE_ADVERBS = {
    "그런데", "그래서", "그러다가", "그러자", "그러나", "그러면",
    "그래가지고", "그러므로", "그렇지만", "그리고",
    "근데",  # 구어
}

# ─────────────────────────────────────────────────────────────────────────────
# 데이터 클래스
# ─────────────────────────────────────────────────────────────────────────────
@dataclass
class Clause:
    clause_id: int
    cunit_id: int
    utterance_id: int
    text: str
    eojeols: list[str]
    morphs: list[Any]
    clause_type: str          # 주절/관형절/명사절/부사절/인용절/...
    trigger_form: str = ""
    trigger_tag: str = ""


@dataclass
class CUnit:
    cunit_id: int
    utterance_id: int
    text: str
    clauses: list[Clause] = field(default_factory=list)
    eojeol_count: int = 0
    morph_count: int = 0
    word_count: int = 0       # MLC-w용: 학교문법 낱말
    terminator_type: str = "" # "EF" | "EC-coord" | "none" — C-unit 종결 형태
    terminator_form: str = "" # 실제 종결 형태소 (예: "다", "고", "어요")


@dataclass
class UtteranceAnalysis:
    utterance_id: int
    text: str
    cunits: list[CUnit] = field(default_factory=list)
    eojeol_count: int = 0
    morph_count: int = 0
    word_count: int = 0
    ec_count: int = 0
    etm_count: int = 0
    etn_count: int = 0


# ─────────────────────────────────────────────────────────────────────────────
# 형태소 분석 + 어절 매핑
# ─────────────────────────────────────────────────────────────────────────────
def _analyze_with_eojeols(text: str, kiwi: Kiwi) -> tuple[list[str], dict[int, list[Any]]]:
    result = kiwi.analyze(text, top_n=1)
    if not result:
        return [], {}
    tokens, _ = result[0]
    eojeols = text.split()

    eojeol_spans = []
    cursor = 0
    for ej in eojeols:
        idx = text.find(ej, cursor)
        eojeol_spans.append((idx, idx + len(ej)))
        cursor = idx + len(ej)

    eojeol_morphs: dict[int, list[Any]] = {}
    for tok in tokens:
        for i, (s, e) in enumerate(eojeol_spans):
            if s <= tok.start < e:
                eojeol_morphs.setdefault(i, []).append(tok)
                break
    return eojeols, eojeol_morphs


def _count_words_school_grammar(morphs: list[Any]) -> int:
    """
    학교문법 기준 낱말 수 카운트.
    조사(JK*, JX, JC)는 별도 단어로 카운트.
    어미·접사·문장부호는 제외.
    """
    count = 0
    for m in morphs:
        tag = m.tag
        # 자립 어휘
        if tag.startswith(("N", "V", "M")) and not tag.startswith(("XS", "XR", "XP", "XSN")):
            count += 1
        # 조사 (학교문법에서 별도 단어)
        elif tag.startswith("J"):
            count += 1
        # IC (감탄사)
        elif tag == "IC":
            count += 1
        # 부정 지정사
        elif tag == "VCN" or tag == "VCP":
            count += 1
    return count


# ─────────────────────────────────────────────────────────────────────────────
# 예외 검사 함수
# ─────────────────────────────────────────────────────────────────────────────
def is_connective_adverb_eojeol(eojeol: str, morphs: list[Any]) -> bool:
    """접속부사 (그래서, 그런데, 그러다가, 근데 등)."""
    if eojeol in CONNECTIVE_ADVERBS:
        return True
    if morphs:
        if all(m.tag in ("MAJ", "SF", "SP") for m in morphs):
            return True
        if morphs[0].form in ("그러", "그렇", "그래", "근") and len(morphs) >= 2:
            if morphs[1].tag == "EC":
                return True
    return False


def is_one_eojeol_adj_adnominal(eojeol: str, morphs: list[Any]) -> bool:
    """
    1어절 형용사 관형절 (논문 2-C(2)).
    - 형용사(VA/VA-I) + ETM이 한 어절을 이룬 경우만.
    - 동사(VV)는 1어절이라도 일반 관형절로 분석 (논문 명시 — '낡은'/'늙은' 포함).
    - 보문절(동격) 처리는 형태소만으로 판단 어려우므로 보수적으로 1어절 형용사만 예외.
    """
    if not morphs or len(morphs) < 2:
        return False
    last = morphs[-1]
    if last.tag != "ETM":
        return False
    # ETM 직전이 형용사여야 함 (VA, VA-I)
    # XSA(형용사 파생접미사)도 포함 — 예: 미안하다 = 미안/NNG + 하/XSA
    prev_is_adj = False
    for m in reversed(morphs[:-1]):
        if m.tag.startswith("VA"):
            prev_is_adj = True
            break
        if m.tag == "XSA":
            prev_is_adj = True
            break
        if m.tag in ("EP",):  # 선어말어미는 건너뜀
            continue
        # 다른 태그를 만나면 형용사 직접 결합이 아님
        break
    return prev_is_adj


def is_one_eojeol_adj_adverbial(eojeol: str, morphs: list[Any]) -> bool:
    """1어절 '형용사+-게' 부사어 (논문 2-D(2))."""
    if not morphs or len(morphs) < 2:
        return False
    last = morphs[-1]
    if last.tag != "EC" or last.form != "게":
        return False
    # -게 앞이 형용사
    for m in reversed(morphs[:-1]):
        if m.tag.startswith("VA") or m.tag == "XSA":
            return True
        if m.tag in ("EP",):
            continue
        break
    # 지시 형용사 (이렇/그렇/저렇/어떻)
    if eojeol in {"이렇게", "그렇게", "저렇게", "어떻게"}:
        return True
    return False


def _seq_match(forms: list[str], pattern: tuple) -> bool:
    """forms 시퀀스에 pattern이 순서대로 등장하는지 (인접 여유 허용)."""
    if not pattern:
        return False
    if len(pattern) == 1:
        return pattern[0] in forms[:3]
    # 첫 항목 위치 찾고 나머지를 그 뒤에서 순서대로
    try:
        i = forms.index(pattern[0])
    except ValueError:
        return False
    rest = pattern[1:]
    idx = 0
    for f in forms[i + 1:i + 5]:
        if idx < len(rest) and f == rest[idx]:
            idx += 1
    return idx == len(rest)


def is_periphrastic_after_etm(next_morphs: list[list[Any]]) -> bool:
    """ETM 직후에 우언적 구성이 따라오는지."""
    candidates = []
    for ej_morphs in next_morphs[:2]:
        candidates.extend(ej_morphs)
    if not candidates:
        return False
    forms = [m.form for m in candidates]
    return any(_seq_match(forms, p) for p in PERIPHRASTIC_AFTER_ETM)


def is_periphrastic_after_ec(
    morphs_at_ec: list[Any],
    next_morphs: list[list[Any]],
) -> bool:
    """EC 직후에 우언적 구성이 따라오는지 (-면 안 되- 등)."""
    if not morphs_at_ec:
        return False
    ec_form = morphs_at_ec[-1].form
    candidates = []
    for ej_morphs in next_morphs[:2]:
        candidates.extend(ej_morphs)
    if not candidates:
        return False
    forms = [m.form for m in candidates]
    for pattern in PERIPHRASTIC_AFTER_EC:
        if not pattern:
            continue
        if pattern[0] != ec_form:
            continue
        rest = pattern[1:]
        idx = 0
        for f in forms[:4]:
            if idx < len(rest) and f == rest[idx]:
                idx += 1
        if idx == len(rest):
            return True
    return False


def is_auxiliary_verb_after_ec(ec_form: str, next_morphs: list[list[Any]]) -> bool:
    """EC 직후 보조용언."""
    if not next_morphs or ec_form not in AUX_LINKING_EC:
        return False
    next_eojeol = next_morphs[0]
    if not next_eojeol:
        return False
    first = next_eojeol[0]
    if first.tag == "VX":
        return True
    if first.tag.startswith(("VV", "VA")) and first.form in AUXILIARY_VERBS:
        return True
    return False


def is_wrapup_verb_after_ec(ec_form: str, next_morphs: list[list[Any]]) -> bool:
    """
    사태 나열 후 마무리 '하-/그러-' (논문 2-A 추가).
    예: 찢어지고 손도 다치고 그랬는데 — 마지막 '그랬는데'의 '그러-'.
    """
    if not next_morphs or ec_form != "고":
        return False
    next_eojeol = next_morphs[0]
    if not next_eojeol:
        return False
    first = next_eojeol[0]
    return first.form in WRAPUP_VERBS


def is_serial_verb_after_ec(
    ec_form: str,
    morphs_at_ec: list[Any],
    next_morphs: list[list[Any]],
) -> bool:
    """동사 연쇄 (-고로 두 동사가 한 동작)."""
    if ec_form != "고":
        return False
    if not morphs_at_ec or not next_morphs:
        return False
    v1 = None
    for m in reversed(morphs_at_ec):
        if m.tag.startswith("VV"):
            v1 = m.form
            break
    if v1 is None:
        return False
    next_eojeol = next_morphs[0]
    v2 = None
    for m in next_eojeol:
        if m.tag.startswith("VV"):
            v2 = m.form
            break
    if v2 is None:
        return False
    return (v1, v2) in SERIAL_VERB_PAIRS


def is_quotative_eojeol(morphs: list[Any]) -> tuple[bool, str]:
    """
    어절이 인용절을 종결시키는지.
    Returns: (is_quotative, ec_or_etm_form)
    """
    if not morphs:
        return False, ""

    # 1. 간접인용 EC (-다고, -라고, -자고, -냐고)
    for m in reversed(morphs):
        if m.tag == "EC" and m.form in INDIRECT_QUOT_EC_FORMS:
            return True, m.form
        if m.tag == "EC":
            break

    # 2. 인용+관형 ETM (-다는, -라는, -자는, -냐는)
    for m in reversed(morphs):
        if m.tag == "ETM" and m.form in QUOTATIVE_ETM_FORMS:
            return True, m.form
        if m.tag == "ETM":
            break

    # 3. 인용격 조사 -라고/JKQ
    for m in reversed(morphs):
        if m.tag == "JKQ":
            return True, m.form

    return False, ""


def is_direct_quote_followed_by_quot_verb(
    last_ending_tag: str,
    last_ending_form: str,
    next_morphs: list[list[Any]],
) -> bool:
    """
    직접인용 패턴: EF 또는 종결 의미의 EC로 끝난 절 직후에 인용동사가 옴.

    예:
    - '있겠구나 생각하면서' (EC 구나 + 인용동사 생각하)
    - '커다래졌어 그러는 거예요' (EC 어 + 인용동사 그러)
    - '주웠어 했더니' (EF 어 + 인용동사 하)
    - '어? 이게 뭐지 하고' (EC 지 + 인용동사 하)

    Kiwi가 의문/감탄 종결을 EF가 아닌 EC로 분석하는 경우도 있어 EC도 검사.
    EC가 종결 의미인지 보수적으로 판단하기 위해 후행 인용동사 존재만으로 결정.
    """
    if last_ending_tag not in ("EF", "EC"):
        return False
    # EC인 경우 종결 의미일 수 있는 형태로 한정 (지, 어, 야, 까, 구나)
    if last_ending_tag == "EC" and last_ending_form not in {
        "지", "어", "아", "야", "까", "을까", "ㄹ까", "구나", "는구나", "네"
    }:
        return False
    if not next_morphs or not next_morphs[0]:
        return False
    next_eojeol = next_morphs[0]
    first = next_eojeol[0]
    # 첫 형태소가 인용동사
    if first.tag.startswith(("VV", "VX")) and first.form in QUOTATIVE_VERBS:
        return True
    # NNG + XSV (생각/NNG + 하/XSV) 패턴
    if (len(next_eojeol) >= 2 and
        first.tag.startswith("NN") and
        first.form in {"생각", "말", "대답"} and
        next_eojeol[1].tag.startswith(("XSV", "VV"))):
        return True
    return False


# ─────────────────────────────────────────────────────────────────────────────
# 핵심 분석
# ─────────────────────────────────────────────────────────────────────────────
def analyze_utterance(
    utterance_id: int,
    text: str,
    kiwi: Kiwi,
    cunit_mode: str = "default",
) -> UtteranceAnalysis:
    """
    발화 한 개를 분석.

    Parameters
    ----------
    cunit_mode : "default" | "strict"
        - "default" (기본, v4): 명백한 대등연결어미(-고/-지만/-거나)만 C-unit 경계.
          -어서/-니까/-어 가지고/-는데는 C-unit 내부 부사절로 처리.
          논문 Appendix 2 분석 사례의 실제 처리에 가까움.
        - "strict": 논문 본문 1-B(1) 형식 규칙 그대로.
          위 어미들도 모두 C-unit 경계로 분리.
    """
    eojeols, eojeol_morphs = _analyze_with_eojeols(text, kiwi)
    if not eojeols:
        return UtteranceAnalysis(utterance_id=utterance_id, text=text)

    n = len(eojeols)
    # 어절별 정보
    info_list = []

    for ej_idx in range(n):
        morphs = eojeol_morphs.get(ej_idx, [])
        info = {
            "boundary": None,
            "tag": "",        # EF / ETM / ETN / EC / EC-coord / Q-EC / Q-ETM / Q-direct
            "form": "",
            "exception": "",
        }

        # 어절 자체 예외 검사
        if is_connective_adverb_eojeol(eojeols[ej_idx], morphs):
            info["exception"] = "접속부사"
            info_list.append(info)
            continue

        if is_one_eojeol_adj_adnominal(eojeols[ej_idx], morphs):
            info["exception"] = "1어절 형용사 관형절"
            info_list.append(info)
            continue

        if is_one_eojeol_adj_adverbial(eojeols[ej_idx], morphs):
            info["exception"] = "1어절 형용사+게 부사어"
            info_list.append(info)
            continue

        # 다음 어절들 (예외 검사용)
        next_morphs = [
            eojeol_morphs.get(j, []) for j in range(ej_idx + 1, min(ej_idx + 3, n))
        ]

        # ─── 인용절 우선 검사 ───
        is_quot, quot_form = is_quotative_eojeol(morphs)
        if is_quot:
            # 간접인용/인용+관형/인용격 조사
            # -다는/-라는/-자는/-냐는: 인용절 + 관형절 결합
            if quot_form in QUOTATIVE_ETM_FORMS:
                # 보문절(동격) 여부는 자동 판정 어려움
                # 보수적으로 인용절+관형절 결합으로 처리
                info["boundary"] = "CLAUSE"
                info["tag"] = "Q-ETM"  # 인용+관형 결합
                info["form"] = quot_form
                info_list.append(info)
                continue
            else:
                # -다고/-라고/-자고/-냐고 또는 JKQ 라고
                info["boundary"] = "CLAUSE"
                info["tag"] = "Q-EC"
                info["form"] = quot_form
                info_list.append(info)
                continue

        # ─── 일반 절 종결 어미 검출 ───
        last_tag = ""
        last_form = ""
        for m in morphs:
            if m.tag in CLAUSE_ENDING_TAGS or m.tag in SENTENCE_ENDING_TAGS:
                last_tag = m.tag
                last_form = m.form
        if not last_tag:
            info_list.append(info)
            continue

        # ─── 직접인용 검사: EF + 다음 어절 인용동사 ───
        if last_tag == "EF":
            if is_direct_quote_followed_by_quot_verb(last_tag, last_form, next_morphs):
                # 이 EF는 종결이 아니라 직접인용절의 종결
                info["boundary"] = "CLAUSE"
                info["tag"] = "Q-direct"
                info["form"] = last_form
                info_list.append(info)
                continue
            # 일반 종결 → C-unit 경계
            info["boundary"] = "CUNIT"
            info["tag"] = "EF"
            info["form"] = last_form
            info_list.append(info)
            continue

        # ─── ETM 처리 ───
        if last_tag == "ETM":
            if is_periphrastic_after_etm(next_morphs):
                info["exception"] = "우언적 구성(ETM)"
                info_list.append(info)
                continue
            info["boundary"] = "CLAUSE"
            info["tag"] = "ETM"
            info["form"] = last_form
            info_list.append(info)
            continue

        # ─── ETN 처리 ───
        if last_tag == "ETN":
            info["boundary"] = "CLAUSE"
            info["tag"] = "ETN"
            info["form"] = last_form
            info_list.append(info)
            continue

        # ─── EC 처리 ───
        if last_tag == "EC":
            # 직접인용 (의문 종결을 EC로 분석한 경우 대응)
            if is_direct_quote_followed_by_quot_verb(last_tag, last_form, next_morphs):
                info["boundary"] = "CLAUSE"
                info["tag"] = "Q-direct"
                info["form"] = last_form
                info_list.append(info)
                continue
            # 우언적 구성
            if is_periphrastic_after_ec(morphs, next_morphs):
                info["exception"] = "우언적 구성(EC)"
                info_list.append(info)
                continue
            # 보조용언 (-어/-아/-여 + 보조동사)
            if is_auxiliary_verb_after_ec(last_form, next_morphs):
                info["exception"] = "보조용언"
                info_list.append(info)
                continue
            # 사태 나열 마무리 '하-/그러-'
            if is_wrapup_verb_after_ec(last_form, next_morphs):
                info["exception"] = "마무리 보조용언"
                info_list.append(info)
                continue
            # 동사 연쇄
            if is_serial_verb_after_ec(last_form, morphs, next_morphs):
                info["exception"] = "동사 연쇄"
                info_list.append(info)
                continue
            # 명사형 EC (-는지/-는가/-나) → 명사절
            if last_form in NOMINAL_EC_FORMS:
                info["boundary"] = "CLAUSE"
                info["tag"] = "EC-nominal"
                info["form"] = last_form
                info_list.append(info)
                continue
            # 명백한 대등연결 (-고/-지만/-거나) → 항상 C-unit 경계
            if last_form in COORDINATE_EC_FORMS:
                info["boundary"] = "CUNIT"
                info["tag"] = "EC-coord"
                info["form"] = last_form
                info_list.append(info)
                continue
            # -어서/-니까/-어 가지고/-는데 처리:
            # default 모드 → 부사절 (C-unit 내부)
            # strict 모드 → C-unit 경계
            if last_form in ADVERBIAL_EC_FORMS_FROM_PAPER:
                if cunit_mode == "strict":
                    info["boundary"] = "CUNIT"
                    info["tag"] = "EC-coord"
                else:
                    info["boundary"] = "CLAUSE"
                    info["tag"] = "EC"
                info["form"] = last_form
                info_list.append(info)
                continue
            # 그 외 EC → 부사절
            info["boundary"] = "CLAUSE"
            info["tag"] = "EC"
            info["form"] = last_form
            info_list.append(info)
            continue

        info_list.append(info)

    # ─── C-unit 그룹핑 ───
    cunit_groups: list[list[int]] = []
    current_cu: list[int] = []
    for ej_idx in range(n):
        current_cu.append(ej_idx)
        is_cu_end = info_list[ej_idx]["boundary"] == "CUNIT"
        is_last = ej_idx == n - 1
        if is_cu_end or is_last:
            if current_cu:
                cunit_groups.append(current_cu)
                current_cu = []

    # ─── 절 그룹핑 ───
    cunits: list[CUnit] = []
    cunit_id_counter = 0
    clause_id_counter = 0

    for cu_indices in cunit_groups:
        cunit_id_counter += 1
        cu_text = " ".join(eojeols[i] for i in cu_indices)
        cu_morphs = []
        for i in cu_indices:
            cu_morphs.extend(eojeol_morphs.get(i, []))

        # C-unit 종결 메타데이터 (마지막 어절의 정보)
        last_info = info_list[cu_indices[-1]]
        if last_info["tag"] == "EF":
            cu_term_type = "EF"
        elif last_info["tag"] == "EC-coord":
            cu_term_type = "EC-coord"
        else:
            cu_term_type = "none"

        cu = CUnit(
            cunit_id=cunit_id_counter,
            utterance_id=utterance_id,
            text=cu_text,
            eojeol_count=len(cu_indices),
            morph_count=len(cu_morphs),
            word_count=_count_words_school_grammar(cu_morphs),
            terminator_type=cu_term_type,
            terminator_form=last_info["form"] if last_info["form"] else "",
        )

        clause_eojeols: list[int] = []
        for ej_idx in cu_indices:
            clause_eojeols.append(ej_idx)
            info = info_list[ej_idx]
            is_cl_end_internal = info["boundary"] == "CLAUSE"
            is_cu_last = ej_idx == cu_indices[-1]

            if is_cl_end_internal or is_cu_last:
                if not clause_eojeols:
                    continue
                clause_id_counter += 1
                cl_text = " ".join(eojeols[i] for i in clause_eojeols)
                cl_morphs = []
                for i in clause_eojeols:
                    cl_morphs.extend(eojeol_morphs.get(i, []))

                # 절 유형 결정
                tag = info["tag"]
                if is_cl_end_internal:
                    if tag == "ETM":
                        ctype = "관형절"
                    elif tag == "ETN":
                        ctype = "명사절"
                    elif tag == "EC-nominal":
                        ctype = "명사절"
                    elif tag == "EC":
                        ctype = "부사절"
                    elif tag == "Q-EC":
                        ctype = "인용절"
                    elif tag == "Q-ETM":
                        ctype = "인용절(관형결합)"
                    elif tag == "Q-direct":
                        ctype = "인용절(직접)"
                    else:
                        ctype = "기타"
                else:
                    # C-unit의 마지막 어절은 항상 그 C-unit의 주절
                    # 종결어미 종류는 C-unit 메타데이터로 별도 관리
                    ctype = "주절"

                cl = Clause(
                    clause_id=clause_id_counter,
                    cunit_id=cunit_id_counter,
                    utterance_id=utterance_id,
                    text=cl_text,
                    eojeols=[eojeols[i] for i in clause_eojeols],
                    morphs=cl_morphs,
                    clause_type=ctype,
                    trigger_form=info["form"],
                    trigger_tag=info["tag"],
                )
                cu.clauses.append(cl)
                clause_eojeols = []

        cunits.append(cu)

    all_morphs = [m for ej_morphs in eojeol_morphs.values() for m in ej_morphs]
    ec_count = sum(1 for m in all_morphs if m.tag == "EC")
    etm_count = sum(1 for m in all_morphs if m.tag == "ETM")
    etn_count = sum(1 for m in all_morphs if m.tag == "ETN")

    return UtteranceAnalysis(
        utterance_id=utterance_id,
        text=text,
        cunits=cunits,
        eojeol_count=n,
        morph_count=len(all_morphs),
        word_count=_count_words_school_grammar(all_morphs),
        ec_count=ec_count,
        etm_count=etm_count,
        etn_count=etn_count,
    )


def split_utterances(text: str, kiwi: Kiwi) -> list[str]:
    utterances = []
    for line in text.split("\n"):
        line = line.strip()
        if not line:
            continue
        sents = kiwi.split_into_sents(line)
        if sents:
            for s in sents:
                t = s.text.strip()
                if t:
                    utterances.append(t)
        else:
            utterances.append(line)
    return utterances


def compute_metrics(analyses: list[UtteranceAnalysis]) -> dict[str, Any]:
    """논문 Table 2와 같은 형식의 지표 산출."""
    n_utt = len(analyses)
    all_cunits = [cu for a in analyses for cu in a.cunits]
    all_clauses = [c for cu in all_cunits for c in cu.clauses]
    n_cunits = len(all_cunits)
    n_clauses = len(all_clauses)

    total_eojeols = sum(a.eojeol_count for a in analyses)
    total_morphs = sum(a.morph_count for a in analyses)
    total_words = sum(a.word_count for a in analyses)

    if n_cunits > 0:
        mlc_e = sum(cu.eojeol_count for cu in all_cunits) / n_cunits
        mlc_w = sum(cu.word_count for cu in all_cunits) / n_cunits
        mlc_m = sum(cu.morph_count for cu in all_cunits) / n_cunits
    else:
        mlc_e = mlc_w = mlc_m = 0.0

    n_main = sum(1 for c in all_clauses if c.clause_type == "주절")
    n_adnom = sum(1 for c in all_clauses if c.clause_type == "관형절")
    n_nom = sum(1 for c in all_clauses if c.clause_type == "명사절")
    n_adv = sum(1 for c in all_clauses if c.clause_type == "부사절")
    n_quot = sum(1 for c in all_clauses if c.clause_type.startswith("인용절"))
    n_subord = n_adnom + n_nom + n_adv + n_quot

    # C-unit 종결 형태별 카운트 (참고 정보)
    n_cu_ef = sum(1 for cu in all_cunits if cu.terminator_type == "EF")
    n_cu_coord = sum(1 for cu in all_cunits if cu.terminator_type == "EC-coord")
    n_cu_none = sum(1 for cu in all_cunits if cu.terminator_type == "none")

    avg_cl_eojeol = sum(len(c.eojeols) for c in all_clauses) / n_clauses if n_clauses else 0
    avg_cl_morph = sum(len(c.morphs) for c in all_clauses) / n_clauses if n_clauses else 0

    return {
        "발화 수": n_utt,
        "C-unit 수": n_cunits,
        "  C-unit (종결어미 EF로 종결)": n_cu_ef,
        "  C-unit (대등연결 EC로 종결)": n_cu_coord,
        "  C-unit (무종결)": n_cu_none,
        "총 어절 수": total_eojeols,
        "총 형태소 수": total_morphs,
        "총 낱말 수 (학교문법)": total_words,
        "MLC-e (C-unit당 어절)": mlc_e,
        "MLC-w (C-unit당 낱말)": mlc_w,
        "MLC-m (C-unit당 형태소)": mlc_m,
        "총 절 수": n_clauses,
        "C-unit당 총 절수": n_clauses / n_cunits if n_cunits else 0,
        "평균 절 길이 (어절)": avg_cl_eojeol,
        "평균 절 길이 (형태소)": avg_cl_morph,
        "주절 수": n_main,
        "관형절 수": n_adnom,
        "C-unit당 관형절수": n_adnom / n_cunits if n_cunits else 0,
        "부사절 수": n_adv,
        "C-unit당 부사절수": n_adv / n_cunits if n_cunits else 0,
        "명사절 수": n_nom,
        "C-unit당 명사절수": n_nom / n_cunits if n_cunits else 0,
        "인용절 수": n_quot,
        "C-unit당 인용절수": n_quot / n_cunits if n_cunits else 0,
        "종속절 수 (관+부+명+인)": n_subord,
        "C-unit당 종속절수": n_subord / n_cunits if n_cunits else 0,
        "종속절 비율": n_subord / n_clauses if n_clauses else 0,
        "연결어미(EC) 출현": sum(a.ec_count for a in analyses),
        "관형사형어미(ETM) 출현": sum(a.etm_count for a in analyses),
        "명사형어미(ETN) 출현": sum(a.etn_count for a in analyses),
    }
