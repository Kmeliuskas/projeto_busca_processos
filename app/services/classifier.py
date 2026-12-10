import re
import unicodedata
from typing import Optional


CATEGORIES = [
    "Prefeitura",
    "Banco",
    "Federal",
    "Estadual",
    "Tribunal",
    "Educação",
    "Saúde",
    "Segurança",
    "Órgão Público",
]


def normalize_text(text: str) -> str:
    """Remove acentos, converte para minúsculas e normaliza espaços."""
    if not text:
        return ""
    decomposed = unicodedata.normalize("NFKD", text)
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", ascii_only).strip().lower()


def classify_category(title: str, organization: str = "", summary: str = "") -> str:
    """Classifica automaticamente a vaga em categorias públicas relevantes."""
    combined = normalize_text(f"{title} {organization} {summary}")
    title_org = normalize_text(f"{title} {organization}")

    # Bancos públicos e instituições financeiras oficiais
    bank_terms = (
        "banco do brasil",
        "caixa economica",
        "banrisul",
        "banese",
        "banpara",
        "banestes",
        "bndes",
        "bacen",
        "banco central",
        "bnb",
        "banco do nordeste",
        "banco da amazonia",
        "basa",
        "brb",
        "banco ",
    )
    if any(t in title_org for t in bank_terms):
        return "Banco"

    # Prefeituras, Câmaras Municipais e autarquias municipais
    muni_terms = (
        "prefeitura",
        "camara municipal",
        "camara de ",
        "municipio de ",
        "municipal",
        "saae",
        "samae",
        "previdencia municipal",
        "autarquia municipal",
    )
    if any(t in title_org for t in muni_terms):
        return "Prefeitura"

    # Tribunais, MP, Defensoria e Procuradorias
    court_terms = (
        "tribunal",
        "ministerio publico",
        "defensoria publica",
        "procuradoria",
        "tj-",
        "tjsp",
        "tjrj",
        "tjmg",
        "trt",
        "tre-",
        "tre ",
        "trf",
        "stj",
        "stf",
        "tst",
        "tce",
        "tcm",
        "tcu",
    )
    if any(t in title_org for t in court_terms):
        return "Tribunal"

    # Segurança Pública e Forças Armadas
    sec_terms = (
        "policia",
        "guarda municipal",
        "bombeiro",
        "exercito",
        "marinha",
        "aeronautica",
        "seguranca publica",
        "socioeducativo",
        "penitenciari",
        "pericia",
        "iml",
    )
    if any(t in title_org for t in sec_terms):
        return "Segurança"

    # Educação (Universidades, IFs, Secretarias de Educação)
    edu_terms = (
        "universidade",
        "instituto federal",
        "cefet",
        "ifsp",
        "ifmg",
        "ifrj",
        "ifba",
        "ifg",
        "ifpr",
        "educacao",
        "escola ",
        "colegio",
        "docente",
    )
    if any(t in title_org for t in edu_terms):
        return "Educação"

    # Saúde (Hospitais, EBSERH, Conselhos de Saúde)
    health_terms = (
        "ebserh",
        "hospital",
        "saude",
        "igesdf",
        "coren",
        "crm",
        "crf",
        "cro",
        "cofen",
        "enfermagem",
        "hemocentro",
        "fiocruz",
    )
    if any(t in title_org for t in health_terms):
        return "Saúde"

    # Órgãos Federais e Conselhos Federais
    fed_terms = (
        "ministerio ",
        "federal",
        "ibge",
        "inss",
        "receita federal",
        "correios",
        "petrobras",
        "ibama",
        "icmbio",
        "incra",
        "anvisa",
        "anac",
        "anatel",
        "aneel",
        "anpd",
        "conselho federal",
        "embrapa",
        "dnit",
        "dpu",
        "agu",
        "cgu",
        "confef",
    )
    if any(t in combined for t in fed_terms):
        return "Federal"

    # Órgãos Estaduais
    state_terms = (
        "estado de ",
        "estado do ",
        "governo do estado",
        "secretaria de estado",
        "estadual",
        "cetesb",
        "sabesp",
        "copasa",
        "cemig",
        "detran",
        "sefaz",
        "metro",
        "cptm",
        "fundacao casa",
    )
    if any(t in title_org for t in state_terms):
        return "Estadual"

    return "Órgão Público"


def parse_salary_max(text: str) -> Optional[float]:
    """Extrai o maior valor salarial em reais mencionado no texto."""
    if not text:
        return None

    values: list[float] = []

    # Padrão "R$ 10,3 mil" ou "R$ 11 mil" ou "17,7 mil"
    for match in re.finditer(r"(?:r\$\s*)?(\d+(?:[.,]\d+)?)\s*mil\b", text, re.IGNORECASE):
        raw = match.group(1).replace(",", ".")
        try:
            val = float(raw) * 1000.0
            if 500 <= val <= 100000:
                values.append(val)
        except ValueError:
            pass

    # Padrão monetário explícito "R$ 10.354,29" ou "R$ 4.370,00" ou "R$ 5200"
    for match in re.finditer(r"r\$\s*(\d{1,3}(?:\.\d{3})*(?:,\d{1,2})?|\d+(?:,\d{1,2})?)", text, re.IGNORECASE):
        raw = match.group(1).replace(".", "").replace(",", ".")
        try:
            val = float(raw)
            if 300 <= val <= 200000:
                values.append(val)
        except ValueError:
            pass

    return max(values) if values else None


def parse_vacancies_count(text: str) -> Optional[int]:
    """Extrai quantidade de vagas a partir de um texto como '1.000 vagas' ou '300'."""
    if not text:
        return None

    cleaned = text.strip()
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})*|\d+", cleaned):
        try:
            val = int(cleaned.replace(".", ""))
            return val if val > 0 else None
        except ValueError:
            return None

    matches = re.findall(r"(\d{1,3}(?:\.\d{3})*|\d+)\s*(?:vagas?|oportunidades?)", cleaned, re.IGNORECASE)
    nums: list[int] = []
    for m in matches:
        try:
            v = int(m.replace(".", ""))
            if 0 < v < 500000:
                nums.append(v)
        except ValueError:
            pass
    return max(nums) if nums else None


def parse_education_level(text: str) -> str:
    """Identifica o nível de escolaridade informado para a vaga."""
    norm = normalize_text(text)
    if not norm:
        return "nao_informado"

    has_fund = any(k in norm for k in ("fundamental", "alfabetizado", "1o grau"))
    has_med = any(k in norm for k in ("medio", "2o grau", "ensino medio"))
    has_tec = "tecnico" in norm
    has_sup = any(k in norm for k in ("superior", "graduacao", "bacharel", "licenciatura", "pos-graduacao"))

    count = sum([has_fund, has_med, has_tec, has_sup])
    if count >= 2:
        return "todos"
    if has_sup:
        return "superior"
    if has_tec:
        return "tecnico"
    if has_med:
        return "medio"
    if has_fund:
        return "fundamental"
    return "nao_informado"
