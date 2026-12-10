from app.connectors.concursos_brasil import ConcursosBrasilConnector
from app.connectors.pci_concursos import PCIConcursosConnector
from app.connectors.querido_diario import QueridoDiarioConnector


def test_pci_listing_parser():
    html = """
    <div class="da" data-url="https://www.pciconcursos.com.br/noticias/prefeitura-campinas">
      <div class="ca"><a href="https://www.pciconcursos.com.br/noticias/prefeitura-campinas">Prefeitura de Campinas</a></div>
      <div class="cc">SP</div>
      <div class="cd">50 vagas até R$ 8.500,00 | Analista e Enfermeiro | Superior</div>
      <div class="ce">30/12/2026</div>
    </div>
    """
    items = PCIConcursosConnector.parse_listing_html(html)
    assert len(items) == 1
    item = items[0]
    assert item.organization == "Prefeitura de Campinas"
    assert item.hint_uf == "SP"
    assert item.vacancies_count == 50
    assert item.salary_max == 8500.0
    assert item.education_level == "superior"
    assert item.registration_deadline == "30/12/2026"


def test_concursos_brasil_listing_parser():
    html = """
    <h2>Concursos Abertos Minas Gerais</h2>
    <table>
      <tr><th>Órgão</th><th>Vagas</th></tr>
      <tr>
        <td><a href="https://concursosnobrasil.com/concursos/mg/prefeitura-uberlandia.html">Prefeitura de Uberlândia</a></td>
        <td>120</td>
      </tr>
      <tr>
        <td><a href="https://concursosnobrasil.com/concursos/mg/previsto.html">Órgão XYZ previsto</a></td>
        <td>10</td>
      </tr>
    </table>
    """
    items = ConcursosBrasilConnector.parse_listing_html(html)
    assert len(items) == 1
    assert items[0].organization == "Prefeitura de Uberlândia"
    assert items[0].hint_uf == "MG"
    assert items[0].vacancies_count == 120


def test_querido_diario_payload_parser():
    payload = {
        "gazettes": [
            {
                "territory_id": "3509502",
                "territory_name": "Campinas",
                "state_code": "SP",
                "date": "2026-12-08",
                "url": "https://data.queridodiario.ok.org.br/3509502/edital.pdf",
                "excerpts": [
                    "EDITAL DE ABERTURA DE CONCURSO PÚBLICO Nº 01/2026 com 25 vagas para cargo de Analista, remuneração R$ 7.200,00, inscrições abertas."
                ],
            },
            {
                "territory_id": "3509502",
                "territory_name": "Campinas",
                "state_code": "SP",
                "date": "2026-12-08",
                "url": "https://data.queridodiario.ok.org.br/3509502/contrato.pdf",
                "excerpts": ["Extrato de contrato de fornecimento de papel."],
            },
        ]
    }
    items = QueridoDiarioConnector.parse_api_payload(payload, '"edital" "concurso publico"')
    assert len(items) == 1
    assert items[0].ibge_code == "3509502"
    assert items[0].hint_city == "Campinas"
    assert items[0].vacancies_count == 25
    assert items[0].salary_max == 7200.0
