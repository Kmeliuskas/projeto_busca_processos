# RadarConcursos — Monitor Ao Vivo de Processos Seletivos e Concursos

Sistema completo para buscar e monitorar **ao vivo** vagas de concursos e processos seletivos públicos (**Prefeituras, Bancos, Órgãos Federais, Estaduais, Tribunais, Educação, Saúde e Segurança**), com filtro por **raio de proximidade no mapa** ou **alcance global**, painel web em tempo real (SSE) e **robô interativo no Telegram**.

## Principais Recursos

- **Busca Livre de Qualquer Vaga**: Pesquise por cargo, órgão, banca, categoria, escolaridade, salário mínimo ou localização.
- **Alcance Configurável (Raio Local, Estados ou Mundo Todo)**:
  - Busca por raio em km com autocomplete dos ~5.570 municípios brasileiros (e busca global via OpenStreetMap/Nominatim) + mapa interativo Leaflet.
  - Por padrão, quando o raio local está ativo, concursos **Nacionais** e do **seu Estado** também são incluídos (com opção para restringir estritamente ao raio).
- **Múltiplos Radares + Painel Ao Vivo (SSE)**:
  - Crie vários Radares simultâneos; o sistema varre automaticamente as fontes a cada 15 minutos (configurável) e exibe um alerta ao vivo na tela: *"Abriu uma vaga X correspondente com o que você precisa!"* com som e notificação opcional do navegador.
- **Robô Interativo no Telegram**:
  - Na carga inicial de cada Radar, envia apenas **1 resumo** (evitando flood). A partir daí, dispara individualmente a ficha completa de cada nova vaga que abrir com botões (`Abrir Edital`, `Favoritar`, `Inscrito`, `Ignorar`).
  - Aceita comandos no chat: `/buscar <termo>`, `/radares`, `/recentes`, `/status` e `/ajuda`.
- **Arquitetura Modular de Conectores**:
  - Fontes incluídas: **PCI Concursos**, **Concursos no Brasil** e **Querido Diário (Diários Oficiais municipais)**.
  - Novos conectores nacionais ou internacionais podem ser adicionados implementando `BaseConnector` em `app/connectors/` e registrando em `app/connectors/registry.py`.

---

## Como Rodar Localmente (Windows)

1. Copie `.env.example` para `.env` (opcional — você também pode configurar tudo direto pelo painel web):
   ```powershell
   Copy-Item .env.example .env
   ```
2. Ative o ambiente virtual e inicie a aplicação:
   ```powershell
   .\venv\Scripts\python.exe run.py
   ```
3. Abra no navegador:
   - **http://127.0.0.1:8000**

---

## Como Configurar o Robô do Telegram

1. No Telegram, converse com **@BotFather** e envie `/newbot` para criar seu bot e copiar o **Bot Token**.
2. No painel web, acesse a aba **🤖 Robô Telegram & Config**, cole o **Bot Token**, salve e envie `/start` para o seu bot no Telegram.
3. O bot responderá imediatamente com o seu **Chat ID**. Cole esse número no painel web, salve e clique em **Testar Robô**.

---

## Como Rodar 24/7 com Docker ou Dokploy (VPS Oracle)

### Opção A — Dokploy (recomendado para VPS)
1. Crie uma **Application** conectada ao repositório Git (`main`, Build Type: **Dockerfile**).
2. Em **Environment**, configure:
   ```env
   DATABASE_URL=sqlite:////app/data/radar_concursos.db
   SCAN_INTERVAL_MINUTES=15
   PANEL_USER=admin
   PANEL_PASSWORD=sua_senha_forte
   ```
   *(Você também pode definir `TELEGRAM_BOT_TOKEN` e `TELEGRAM_CHAT_ID` aqui ou direto pelo Painel Web.)*
3. Em **Advanced → Volumes**, adicione um **Volume Mount** para persistir o banco SQLite:
   - **Volume Name**: `radar-concursos-data`
   - **Mount Path**: `/app/data`
4. Em **Domains**, aponte seu domínio (ou `sslip.io`) para **Container Port `8000`**.

### Opção B — Docker Compose
```bash
docker compose up -d --build
```

---

## Executar Testes Automatizados

```powershell
.\venv\Scripts\python.exe -m pytest -v
```
