from app.connectors.base import BaseConnector
from app.connectors.concursos_brasil import ConcursosBrasilConnector
from app.connectors.pci_concursos import PCIConcursosConnector
from app.connectors.querido_diario import QueridoDiarioConnector


class ConnectorRegistry:
    """Registro central de conectores plugáveis."""

    def __init__(self):
        self._connectors: list[BaseConnector] = [
            PCIConcursosConnector(),
            ConcursosBrasilConnector(),
            QueridoDiarioConnector(),
        ]

    def all(self) -> list[BaseConnector]:
        return list(self._connectors)

    def register(self, connector: BaseConnector) -> None:
        self._connectors.append(connector)

    def get_enabled(self, eff_settings: dict) -> list[BaseConnector]:
        mapping = {
            "pci_concursos": eff_settings.get("enable_pci", True),
            "concursos_brasil": eff_settings.get("enable_concursos_brasil", True),
            "querido_diario": eff_settings.get("enable_querido_diario", True),
        }
        return [c for c in self._connectors if mapping.get(c.id, True)]


registry = ConnectorRegistry()
