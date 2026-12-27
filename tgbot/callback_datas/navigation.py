from aiogram.filters.callback_data import CallbackData


class MenuNavigation(CallbackData, prefix="menpag"):
    to: str


class SettingsNavigation(CallbackData, prefix="sepag"):
    to: str


class BotSettingsNavigation(CallbackData, prefix="bspag"):
    to: str


class ItemsSettingsNavigation(CallbackData, prefix="ispag"):
    to: str


class InstructionNavigation(CallbackData, prefix="inspag"):
    to: str


class ProfileNavigation(CallbackData, prefix="propag"):
    to: str


class MessagesNavigation(CallbackData, prefix="mespag"):
    to: str


class QuickSection(CallbackData, prefix="quicksec"):
    section: str


class StatsNavigation(CallbackData, prefix="stapag"):
    to: str


class StatsChart(CallbackData, prefix="stachart"):
    period: str
    metric: str


class AutomationHub(CallbackData, prefix="autohub"):
    page: int = 0


class SettingsHub(CallbackData, prefix="sethub"):
    page: int = 0


class LogsNavigation(CallbackData, prefix="lopag"):
    to: str


class ReviewMonitorNavigation(CallbackData, prefix="rmpag"):
    to: str


class ErrorStatsNavigation(CallbackData, prefix="errpag"):
    to: str
