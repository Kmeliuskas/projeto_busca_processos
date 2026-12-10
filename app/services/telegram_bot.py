import html
import logging
from typing import Optional

from sqlalchemy import desc, or_
from telegram import Bot, InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
)

from app.database import SessionLocal
from app.models import Radar, ScanRun, Vacancy
from app.services.classifier import normalize_text
from app.services.events import event_bus
from app.services.settings_store import get_effective_settings

logger = logging.getLogger(__name__)


EDU_LABELS = {
    "fundamental": "Ensino Fundamental",
    "medio": "Ensino Médio",
    "tecnico": "Ensino Técnico",
    "superior": "Ensino Superior",
    "todos": "Vários Níveis",
    "nao_informado": "Não informado",
}


def format_vacancy_html(
    vacancy: Vacancy,
    radar_name: Optional[str] = None,
    distance_km: Optional[float] = None,
) -> str:
    """Formata a ficha completa da vaga em HTML para envio no Telegram."""
    e = html.escape
    lines: list[str] = []
    if radar_name:
        lines.append(f"🚨 <b>Abriu uma vaga correspondente!</b>")
        lines.append(f"🎯 <b>Radar:</b> {e(radar_name)}")
    else:
        lines.append("📌 <b>Detalhes da Vaga</b>")

    lines.append(f"🏛️ <b>{e(vacancy.title)}</b>")
    if vacancy.organization and vacancy.organization != vacancy.title:
        lines.append(f"🏢 <b>Órgão:</b> {e(vacancy.organization)}")
    lines.append(f"🏷️ <b>Categoria:</b> {e(vacancy.category)}")

    if vacancy.scope_type == "national":
        loc_str = "Abrangência Nacional (Brasil)"
    elif vacancy.city and vacancy.state_uf:
        loc_str = f"{vacancy.city}/{vacancy.state_uf}"
    elif vacancy.state_uf:
        loc_str = f"Estado: {vacancy.state_uf}"
    else:
        loc_str = vacancy.country or "Global"

    if distance_km is not None and vacancy.scope_type == "municipal":
        loc_str += f" (📍 {distance_km:.1f} km)"
    lines.append(f"🗺️ <b>Local:</b> {e(loc_str)}")

    if vacancy.roles_text:
        lines.append(f"💼 <b>Cargos:</b> {e(vacancy.roles_text)}")
    if vacancy.vacancies_text or vacancy.vacancies_count:
        v_txt = vacancy.vacancies_text or f"{vacancy.vacancies_count} vagas"
        lines.append(f"👥 <b>Vagas:</b> {e(v_txt)}")
    if vacancy.salary_text or vacancy.salary_max:
        s_txt = vacancy.salary_text or f"até R$ {vacancy.salary_max:,.2f}"
        lines.append(f"💰 <b>Salário:</b> {e(s_txt)}")

    edu_label = EDU_LABELS.get(vacancy.education_level, vacancy.education_level)
    lines.append(f"🎓 <b>Escolaridade:</b> {e(edu_label)}")

    if vacancy.registration_deadline:
        lines.append(f"📅 <b>Inscrições:</b> {e(vacancy.registration_deadline)}")
    if vacancy.banca:
        lines.append(f"📝 <b>Banca:</b> {e(vacancy.banca)}")
    if vacancy.summary:
        lines.append(f"\n📋 {e(vacancy.summary[:450])}")

    lines.append(f"\n🔎 <i>Fonte: {e(vacancy.source)}</i>")
    return "\n".join(lines)


def build_vacancy_keyboard(vacancy: Vacancy) -> InlineKeyboardMarkup:
    link = vacancy.edital_url or vacancy.external_url
    buttons = [
        [InlineKeyboardButton("📄 Abrir Edital / Página", url=link)],
        [
            InlineKeyboardButton("⭐ Favoritar", callback_data=f"vac_status:{vacancy.id}:favorite"),
            InlineKeyboardButton("✅ Inscrito", callback_data=f"vac_status:{vacancy.id}:applied"),
            InlineKeyboardButton("🚫 Ignorar", callback_data=f"vac_status:{vacancy.id}:ignored"),
        ],
    ]
    return InlineKeyboardMarkup(buttons)


class TelegramBotService:
    """Gerencia o Bot interativo do Telegram (notificações e comandos)."""

    def __init__(self):
        self._app: Optional[Application] = None
        self._token: str = ""
        self._bot_username: Optional[str] = None
        self._running: bool = False

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def bot_username(self) -> Optional[str]:
        return self._bot_username

    async def start(self, token: str) -> None:
        token = (token or "").strip()
        if not token:
            await self.stop()
            return
        if self._running and self._token == token:
            return

        await self.stop()
        try:
            app = Application.builder().token(token).build()
            app.add_handler(CommandHandler("start", self._cmd_start))
            app.add_handler(CommandHandler("ajuda", self._cmd_start))
            app.add_handler(CommandHandler("buscar", self._cmd_buscar))
            app.add_handler(CommandHandler("radares", self._cmd_radares))
            app.add_handler(CommandHandler("recentes", self._cmd_recentes))
            app.add_handler(CommandHandler("status", self._cmd_status))
            app.add_handler(CallbackQueryHandler(self._on_callback, pattern=r"^vac_status:"))

            await app.initialize()
            me = await app.bot.get_me()
            await app.start()
            if app.updater:
                await app.updater.start_polling(drop_pending_updates=True)

            self._app = app
            self._token = token
            self._bot_username = me.username
            self._running = True
            logger.info("Bot do Telegram iniciado: @%s", me.username)
        except Exception as exc:
            logger.warning("Não foi possível iniciar o Bot do Telegram: %s", exc)
            self._app = None
            self._token = ""
            self._bot_username = None
            self._running = False

    async def stop(self) -> None:
        if self._app is not None:
            try:
                if self._app.updater and self._app.updater.running:
                    await self._app.updater.stop()
                if self._app.running:
                    await self._app.stop()
                await self._app.shutdown()
            except Exception as exc:
                logger.warning("Erro ao encerrar Bot do Telegram: %s", exc)
        self._app = None
        self._token = ""
        self._bot_username = None
        self._running = False

    async def reload_from_db(self) -> None:
        with SessionLocal() as db:
            eff = get_effective_settings(db)
        await self.start(eff["telegram_bot_token"])

    async def send_vacancy_alert(
        self,
        vacancy: Vacancy,
        radar_name: str,
        distance_km: Optional[float] = None,
    ) -> bool:
        with SessionLocal() as db:
            eff = get_effective_settings(db)
        token = eff["telegram_bot_token"]
        chat_id = eff["telegram_chat_id"]
        if not token or not chat_id:
            return False

        bot = self._app.bot if (self._app and self._token == token) else Bot(token=token)
        try:
            await bot.send_message(
                chat_id=chat_id,
                text=format_vacancy_html(vacancy, radar_name=radar_name, distance_km=distance_km),
                parse_mode=ParseMode.HTML,
                reply_markup=build_vacancy_keyboard(vacancy),
                disable_web_page_preview=True,
            )
            return True
        except Exception as exc:
            logger.warning("Falha ao enviar alerta Telegram: %s", exc)
            return False

    async def send_baseline_summary(
        self,
        radar_name: str,
        count: int,
        sample_vacancies: list[Vacancy],
    ) -> bool:
        if count <= 0:
            return False
        with SessionLocal() as db:
            eff = get_effective_settings(db)
        token = eff["telegram_bot_token"]
        chat_id = eff["telegram_chat_id"]
        if not token or not chat_id:
            return False

        e = html.escape
        lines = [
            f"📡 <b>Radar ativado: {e(radar_name)}</b>",
            f"Encontrei <b>{count}</b> vagas abertas já correspondentes na carga inicial.",
            "Para evitar flood, todas foram carregadas no seu Painel Web e a partir de agora vou te avisar individualmente sempre que abrir uma nova vaga!\n",
        ]
        for v in sample_vacancies[:5]:
            loc = f"{v.city}/{v.state_uf}" if v.city and v.state_uf else (v.state_uf or "Nacional")
            sal = f" • {v.salary_text}" if v.salary_text else ""
            lines.append(f"• <b>{e(v.title)}</b> ({e(loc)}{e(sal)})")

        bot = self._app.bot if (self._app and self._token == token) else Bot(token=token)
        try:
            await bot.send_message(
                chat_id=chat_id,
                text="\n".join(lines),
                parse_mode=ParseMode.HTML,
                disable_web_page_preview=True,
            )
            return True
        except Exception as exc:
            logger.warning("Falha ao enviar resumo inicial Telegram: %s", exc)
            return False

    @staticmethod
    async def send_test_message(token: str, chat_id: str) -> tuple[bool, str, Optional[str]]:
        if not token or not chat_id:
            return False, "Informe o Bot Token e o Chat ID antes de testar.", None
        try:
            bot = Bot(token=token.strip())
            me = await bot.get_me()
            await bot.send_message(
                chat_id=chat_id.strip(),
                text=(
                    "✅ <b>RadarConcursos conectado com sucesso!</b>\n"
                    "Seu robô já está pronto para enviar alertas ao vivo e fichas completas das vagas.\n"
                    "Use /ajuda para ver os comandos disponíveis."
                ),
                parse_mode=ParseMode.HTML,
            )
            return True, f"Mensagem enviada com sucesso pelo bot @{me.username}!", me.username
        except Exception as exc:
            return False, f"Erro ao conectar no Telegram: {exc}", None

    async def _cmd_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not update.effective_message or not update.effective_chat:
            return
        chat_id = update.effective_chat.id
        msg = (
            "👋 <b>Olá! Eu sou o Robô do RadarConcursos.</b>\n\n"
            f"🆔 Seu <b>Chat ID</b> é: <code>{chat_id}</code>\n"
            "<i>(Cole esse número nas configurações do painel web para receber alertas automáticos!)</i>\n\n"
            "<b>Comandos disponíveis:</b>\n"
            "• /buscar &lt;termo&gt; — Busca vagas por cargo, prefeitura, banco ou cidade\n"
            "• /radares — Lista seus radares de monitoramento\n"
            "• /recentes — Mostra as 5 vagas mais recentes\n"
            "• /status — Status do monitor ao vivo\n"
            "• /ajuda — Mostra esta mensagem"
        )
        await update.effective_message.reply_text(msg, parse_mode=ParseMode.HTML)

    async def _cmd_buscar(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not update.effective_message:
            return
        term = " ".join(context.args).strip() if context.args else ""
        if not term:
            await update.effective_message.reply_text("Use assim: <code>/buscar enfermeiro</code> ou <code>/buscar banco</code>", parse_mode=ParseMode.HTML)
            return

        with SessionLocal() as db:
            rows = (
                db.query(Vacancy)
                .filter(Vacancy.status != "ignored")
                .order_by(desc(Vacancy.first_seen_at))
                .limit(300)
                .all()
            )
        norm_term = normalize_text(term)
        matches = [
            v
            for v in rows
            if norm_term
            in normalize_text(
                f"{v.title} {v.organization} {v.roles_text} {v.city or ''} {v.state_uf or ''} {v.category} {v.summary}"
            )
        ][:5]

        if not matches:
            await update.effective_message.reply_text(f"Nenhuma vaga encontrada para <b>{html.escape(term)}</b>.", parse_mode=ParseMode.HTML)
            return

        for v in matches:
            await update.effective_message.reply_text(
                format_vacancy_html(v),
                parse_mode=ParseMode.HTML,
                reply_markup=build_vacancy_keyboard(v),
                disable_web_page_preview=True,
            )

    async def _cmd_radares(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not update.effective_message:
            return
        with SessionLocal() as db:
            radars = db.query(Radar).order_by(Radar.id).all()
        if not radars:
            await update.effective_message.reply_text("Nenhum Radar configurado ainda. Crie um no painel web!")
            return
        lines = ["📡 <b>Seus Radares configurados:</b>\n"]
        for r in radars:
            status = "🟢 Ativo" if r.active else "⏸️ Pausado"
            kws = ", ".join(r.keywords) if r.keywords else "Qualquer vaga"
            if r.scope_mode == "global":
                scope = "🌍 Mundo Todo"
            elif r.scope_mode == "states":
                scope = f"🗺️ Estados: {', '.join(r.target_states) or 'Todos'}"
            else:
                scope = f"📍 Raio {int(r.radius_km)} km de {r.center_label or 'centro'}"
            lines.append(f"• <b>{html.escape(r.name)}</b> ({status})\n  Termos: {html.escape(kws)} | {html.escape(scope)}")
        await update.effective_message.reply_text("\n".join(lines), parse_mode=ParseMode.HTML)

    async def _cmd_recentes(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not update.effective_message:
            return
        with SessionLocal() as db:
            rows = (
                db.query(Vacancy)
                .filter(Vacancy.status != "ignored")
                .order_by(desc(Vacancy.first_seen_at))
                .limit(5)
                .all()
            )
        if not rows:
            await update.effective_message.reply_text("Ainda não há vagas coletadas. Aguarde a primeira varredura!")
            return
        for v in rows:
            await update.effective_message.reply_text(
                format_vacancy_html(v),
                parse_mode=ParseMode.HTML,
                reply_markup=build_vacancy_keyboard(v),
                disable_web_page_preview=True,
            )

    async def _cmd_status(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not update.effective_message:
            return
        with SessionLocal() as db:
            total_v = db.query(Vacancy).count()
            active_r = db.query(Radar).filter(Radar.active.is_(True)).count()
            last_scan = db.query(ScanRun).order_by(desc(ScanRun.id)).first()
            eff = get_effective_settings(db)

        last_info = "Nenhuma ainda"
        if last_scan and last_scan.finished_at:
            last_info = f"{last_scan.finished_at.strftime('%d/%m/%Y %H:%M UTC')} ({last_scan.vacancies_found} vagas)"
        msg = (
            "📊 <b>Status do RadarConcursos</b>\n\n"
            f"• Vagas monitoradas: <b>{total_v}</b>\n"
            f"• Radares ativos: <b>{active_r}</b>\n"
            f"• Intervalo: <b>{eff['scan_interval_minutes']} min</b>\n"
            f"• Última varredura: <b>{html.escape(last_info)}</b>"
        )
        await update.effective_message.reply_text(msg, parse_mode=ParseMode.HTML)

    async def _on_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        query = update.callback_query
        if not query or not query.data:
            return
        parts = query.data.split(":")
        if len(parts) != 3:
            await query.answer("Ação inválida.")
            return
        _, vac_id_str, new_status = parts
        if new_status not in ("favorite", "applied", "ignored", "new"):
            await query.answer("Status inválido.")
            return

        try:
            vac_id = int(vac_id_str)
        except ValueError:
            await query.answer("Vaga inválida.")
            return

        with SessionLocal() as db:
            vac = db.get(Vacancy, vac_id)
            if not vac:
                await query.answer("Vaga não encontrada.")
                return
            vac.status = new_status
            db.commit()

        labels = {
            "favorite": "⭐ Marcada como Favorita!",
            "applied": "✅ Marcada como Inscrito!",
            "ignored": "🚫 Vaga Ignorada!",
            "new": "🔄 Marcada como Nova!",
        }
        event_bus.publish("vacancy_updated", {"vacancy_id": vac_id, "status": new_status})
        await query.answer(labels[new_status])


telegram_service = TelegramBotService()
