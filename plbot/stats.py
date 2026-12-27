import json
import math
from settings import _write_json_atomic, _backup_broken_file
import logging
import os
import threading
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

# Импорт путей из центрального модуля
import paths


STATS_FILE = paths.STATS_FILE
logger = logging.getLogger("seal.stats")

# Сколько дней хранить дневной журнал (чтобы файл не рос бесконечно).
DAILY_RETENTION_DAYS = 400

# Все записи статистики идут из разных потоков (daemon workers) — сериализуем.
_lock = threading.RLock()

# Метрики для текстового графика (см. render_daily_chart).
CHART_METRICS = {
    "sales_sum": ("Выручка", "₽"),
    "sales_count": ("Продажи", "шт"),
    "refund_count": ("Возвраты", "шт"),
    "raises_sum": ("Поднятия", "₽"),
}

# Символы градиента для хвоста столбика графика.
_BAR_BLOCKS = "▁▂▃▄▅▆▇█"


def _empty_day() -> dict[str, Any]:
    return {
        "sales_count": 0,
        "sales_sum": 0.0,
        "refund_count": 0,
        "refund_sum": 0.0,
        "reviews_count": 0,
        "raises_sum": 0.0,
        "items": {},
    }


@dataclass
class Stats:
    bot_launch_time: datetime | None
    month_started_at: datetime | None
    month_key: str
    sales_total_count: int
    reviews_total_count: int
    refund_total_count: int
    sales_total_sum: float
    refund_total_sum: float
    raises_total_sum: float
    sales_month_count: int
    reviews_month_count: int
    refund_month_count: int
    sales_month_sum: float
    refund_month_sum: float
    raises_month_sum: float
    # Дата начала ведения дневного журнала (до неё есть только агрегаты).
    daily_started_at: datetime | None = None
    # Дневной журнал: "YYYY-MM-DD" -> счётчики дня + items {name: {count, sum}}.
    daily: dict[str, dict[str, Any]] = field(default_factory=dict)


_stats = Stats(
    bot_launch_time=None,
    month_started_at=None,
    month_key="",
    sales_total_count=0,
    reviews_total_count=0,
    refund_total_count=0,
    sales_total_sum=0.0,
    refund_total_sum=0.0,
    raises_total_sum=0.0,
    sales_month_count=0,
    reviews_month_count=0,
    refund_month_count=0,
    sales_month_sum=0.0,
    refund_month_sum=0.0,
    raises_month_sum=0.0,
)


def get_stats() -> Stats:
    with _lock:
        ensure_month_window()
        return _stats


def set_stats(new):
    global _stats
    with _lock:
        _stats = new
        ensure_month_window()
        save_stats()


def _month_key_now() -> str:
    return datetime.now().strftime("%Y-%m")


def ensure_month_window():
    """Проверяет границу месяца и сбрасывает только месячные счётчики."""
    with _lock:
        if _stats.daily_started_at is None:
            _stats.daily_started_at = datetime.now()

        if _stats.month_key == "":
            _stats.month_key = _month_key_now()
            _stats.month_started_at = datetime.now()
            return

        current_key = _month_key_now()
        if _stats.month_key == current_key:
            return

        _stats.month_key = current_key
        _stats.month_started_at = datetime.now()
        _stats.sales_month_count = 0
        _stats.reviews_month_count = 0
        _stats.refund_month_count = 0
        _stats.sales_month_sum = 0.0
        _stats.refund_month_sum = 0.0
        _stats.raises_month_sum = 0.0


def _normalize_amount(value: Any) -> float:
    try:
        amount = float(value)
        return round(amount, 2) if math.isfinite(amount) else 0.0
    except Exception:
        return 0.0


def _today_key() -> str:
    return date.today().isoformat()


def _day(key: str | None = None) -> dict[str, Any]:
    key = key or _today_key()
    day = _stats.daily.get(key)
    if not isinstance(day, dict):
        day = _empty_day()
        _stats.daily[key] = day
    else:
        for k, v in _empty_day().items():
            day.setdefault(k, v if not isinstance(v, dict) else {})
    return day


def _prune_daily():
    cutoff = (date.today() - timedelta(days=DAILY_RETENTION_DAYS)).isoformat()
    for key in [k for k in _stats.daily if k < cutoff]:
        _stats.daily.pop(key, None)


def record_new_deal(amount: float, item_name: str | None = None):
    with _lock:
        ensure_month_window()
        val = _normalize_amount(amount)
        _stats.sales_total_count += 1
        _stats.sales_month_count += 1
        _stats.sales_total_sum = round(_stats.sales_total_sum + val, 2)
        _stats.sales_month_sum = round(_stats.sales_month_sum + val, 2)

        day = _day()
        day["sales_count"] += 1
        day["sales_sum"] = round(day["sales_sum"] + val, 2)
        name = str(item_name or "").strip()
        if name:
            item = day["items"].setdefault(name, {"count": 0, "sum": 0.0})
            item["count"] = int(item.get("count", 0)) + 1
            item["sum"] = round(float(item.get("sum", 0.0)) + val, 2)
        save_stats()


def record_review():
    with _lock:
        ensure_month_window()
        _stats.reviews_total_count += 1
        _stats.reviews_month_count += 1
        _day()["reviews_count"] += 1
        save_stats()


def record_refund(amount: float):
    with _lock:
        ensure_month_window()
        val = _normalize_amount(amount)
        _stats.refund_total_count += 1
        _stats.refund_month_count += 1
        _stats.refund_total_sum = round(_stats.refund_total_sum + val, 2)
        _stats.refund_month_sum = round(_stats.refund_month_sum + val, 2)
        day = _day()
        day["refund_count"] += 1
        day["refund_sum"] = round(day["refund_sum"] + val, 2)
        save_stats()


def record_raise(amount: float):
    with _lock:
        ensure_month_window()
        val = _normalize_amount(amount)
        _stats.raises_total_sum = round(_stats.raises_total_sum + val, 2)
        _stats.raises_month_sum = round(_stats.raises_month_sum + val, 2)
        day = _day()
        day["raises_sum"] = round(day["raises_sum"] + val, 2)
        save_stats()


# ---------------------------------------------------------------------------
# Агрегаты по дневному журналу
# ---------------------------------------------------------------------------

def period_days(period: str, today: date | None = None) -> list[str]:
    """
    Ключи дней периода:
    - week    — последние 7 дней, включая сегодня;
    - calweek — текущая календарная неделя: с понедельника по сегодня;
    - month   — с 1-го числа текущего календарного месяца по сегодня.
    """
    today = today or date.today()
    if period == "week":
        start = today - timedelta(days=6)
    elif period == "calweek":
        start = today - timedelta(days=today.weekday())
    elif period == "month":
        start = today.replace(day=1)
    else:
        raise ValueError(f"Неизвестный период: {period}")
    days = (today - start).days + 1
    return [(start + timedelta(days=i)).isoformat() for i in range(days)]


def summarize_days(keys: list[str]) -> dict[str, Any]:
    """Суммирует дневной журнал по указанным дням."""
    with _lock:
        result = _empty_day()
        items: dict[str, dict[str, Any]] = {}
        best_day: tuple[str, float] | None = None
        days_with_data = 0
        for key in keys:
            day = _stats.daily.get(key)
            if not isinstance(day, dict):
                continue
            days_with_data += 1
            for field_name in ("sales_count", "refund_count", "reviews_count"):
                result[field_name] += int(day.get(field_name, 0) or 0)
            for field_name in ("sales_sum", "refund_sum", "raises_sum"):
                result[field_name] = round(result[field_name] + _normalize_amount(day.get(field_name, 0.0)), 2)
            for name, data in (day.get("items") or {}).items():
                agg = items.setdefault(name, {"count": 0, "sum": 0.0})
                agg["count"] += int(data.get("count", 0) or 0)
                agg["sum"] = round(agg["sum"] + _normalize_amount(data.get("sum", 0.0)), 2)
            day_sum = _normalize_amount(day.get("sales_sum", 0.0))
            if day_sum > 0 and (best_day is None or day_sum > best_day[1]):
                best_day = (key, day_sum)

        top_item = None
        if items:
            # Популярный = больше всего продаж; при равенстве — больше выручка.
            name, data = max(items.items(), key=lambda kv: (kv[1]["count"], kv[1]["sum"]))
            top_item = {"name": name, "count": data["count"], "sum": data["sum"]}

        result["items"] = items
        result["best_day"] = {"date": best_day[0], "sum": best_day[1]} if best_day else None
        result["top_item"] = top_item
        result["days_with_data"] = days_with_data
        return result


def daily_values(period: str, today: date | None = None) -> list[dict[str, Any]]:
    """
    Значения дневного журнала по дням периода (от старых к новым).

    Каждый элемент: {"date": "YYYY-MM-DD", "sales_count": int, "sales_sum": float,
    "refund_count": int, "refund_sum": float, "raises_sum": float}.

    :param period: "week", "calweek" или "month" (см. period_days).
    :return: список словарей по каждому дню периода.
    """
    with _lock:
        result: list[dict[str, Any]] = []
        for key in period_days(period, today):
            day = _stats.daily.get(key)
            if not isinstance(day, dict):
                day = {}
            result.append({
                "date": key,
                "sales_count": int(day.get("sales_count", 0) or 0),
                "sales_sum": _normalize_amount(day.get("sales_sum", 0.0)),
                "refund_count": int(day.get("refund_count", 0) or 0),
                "refund_sum": _normalize_amount(day.get("refund_sum", 0.0)),
                "raises_sum": _normalize_amount(day.get("raises_sum", 0.0)),
            })
        return result


def _fmt_chart_number(value: float) -> str:
    """Целое число с пробелами-разделителями тысяч: 12450 -> '12 450'."""
    return f"{int(round(value)):,}".replace(",", " ")


def render_daily_chart(period: str, metric: str = "sales_sum", width: int = 14) -> list[str]:
    """
    Текстовый столбчатый график по дневному журналу (Unicode-блоки, без matplotlib).

    :param period: "week", "calweek" или "month".
    :param metric: ключ из CHART_METRICS (sales_sum, sales_count, refund_count, raises_sum).
    :param width: максимальная ширина столбика в символах.
    :return: список строк графика (без HTML) — по одной на день.
    """
    if metric not in CHART_METRICS:
        metric = "sales_sum"

    series = daily_values(period)
    values = [day[metric] for day in series]
    max_value = max(values) if values else 0.0

    lines: list[str] = []
    for day, value in zip(series, values):
        day_label = day["date"][5:].replace("-", ".")  # YYYY-MM-DD -> MM.DD
        if max_value <= 0 or value <= 0:
            lines.append(f"{day_label} │—")
            continue

        filled = value / max_value * width
        full = int(filled)
        tail = ""
        frac = filled - full
        if full < width and frac >= 0.15:
            tail = _BAR_BLOCKS[min(len(_BAR_BLOCKS) - 1, int(frac * len(_BAR_BLOCKS)))]

        bar = "█" * full + tail
        unit = CHART_METRICS[metric][1]
        value_str = _fmt_chart_number(value)
        suffix = unit if unit == "₽" else f" {unit}"
        lines.append(f"{day_label} │{bar} {value_str}{suffix}")

    return lines


def chart_period_total(period: str, metric: str = "sales_sum") -> float:
    """Сумма метрики за период (для подписи под графиком)."""
    if metric not in CHART_METRICS:
        metric = "sales_sum"
    return round(sum(day[metric] for day in daily_values(period)), 2)


def _from_legacy(data: dict[str, Any]) -> dict[str, Any]:
    """
    Миграция старого формата:
    deals_completed -> sales_total_count
    earned_money -> sales_total_sum
    refunded_money -> refund_total_sum
    Дневного журнала в старых файлах нет — он начинается с момента обновления.
    """
    daily = data.get("daily")
    migrated = {
        "bot_launch_time": data.get("bot_launch_time"),
        "month_started_at": data.get("month_started_at"),
        "month_key": data.get("month_key", ""),
        "sales_total_count": int(data.get("sales_total_count", data.get("deals_completed", 0)) or 0),
        "reviews_total_count": int(data.get("reviews_total_count", 0) or 0),
        "refund_total_count": int(data.get("refund_total_count", 0) or 0),
        "sales_total_sum": _normalize_amount(data.get("sales_total_sum", data.get("earned_money", 0.0))),
        "refund_total_sum": _normalize_amount(data.get("refund_total_sum", data.get("refunded_money", 0.0))),
        "raises_total_sum": _normalize_amount(data.get("raises_total_sum", 0.0)),
        "sales_month_count": int(data.get("sales_month_count", 0) or 0),
        "reviews_month_count": int(data.get("reviews_month_count", 0) or 0),
        "refund_month_count": int(data.get("refund_month_count", 0) or 0),
        "sales_month_sum": _normalize_amount(data.get("sales_month_sum", 0.0)),
        "refund_month_sum": _normalize_amount(data.get("refund_month_sum", 0.0)),
        "raises_month_sum": _normalize_amount(data.get("raises_month_sum", 0.0)),
        "daily_started_at": data.get("daily_started_at"),
        "daily": daily if isinstance(daily, dict) else {},
    }
    return migrated


def _parse_dt(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except Exception:
        return None


_save_blocked = False


def save_stats():
    """Сохраняет статистику в файл (атомарно, через временный файл)."""
    with _lock:
        try:
            if _save_blocked:
                logger.error("Запись статистики заблокирована до успешной загрузки файла")
                return
            ensure_month_window()
            _prune_daily()
            data = asdict(_stats)
            for key in ("bot_launch_time", "month_started_at", "daily_started_at"):
                if data.get(key):
                    data[key] = data[key].isoformat()

            _write_json_atomic(STATS_FILE, data)
        except Exception as e:
            logger.error("Ошибка при сохранении статистики: %s", e)


def load_stats():
    """Загружает статистику из файла"""
    global _stats, _save_blocked
    with _lock:
        try:
            if os.path.exists(STATS_FILE):
                with open(STATS_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)

                data = _from_legacy(data)
                for key in ("bot_launch_time", "month_started_at", "daily_started_at"):
                    data[key] = _parse_dt(data.get(key))

                _stats = Stats(**data)
                ensure_month_window()
                logger.info("Статистика успешно загружена из файла")
            else:
                logger.warning("Файл статистики не найден, используются значения по умолчанию")
                ensure_month_window()
            _save_blocked = False
        except Exception as e:
            _save_blocked = True
            if isinstance(e, (ValueError, TypeError, AttributeError, OverflowError)):
                backup = _backup_broken_file(STATS_FILE)
                if backup:
                    logger.warning("Исходный файл статистики сохранён: %s", backup)
                    _save_blocked = False
            logger.error("Ошибка при загрузке статистики: %s", e)
            logger.warning("Используются значения по умолчанию")
            ensure_month_window()
