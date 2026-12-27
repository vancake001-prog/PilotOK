from settings import get_json as read_settings, set_json as write_settings
from dataclasses import dataclass
from logging import getLogger

# Импорт путей из центрального модуля
import paths


logger = getLogger("seal.data")


# Класс для хранения информации о файле данных
@dataclass
class DataFile:
    name: str
    path: str
    default: list | dict


INITIALIZED_USERS = DataFile(
    name="initialized_users",
    path=paths.INITIALIZED_USERS_FILE,
    default={}  # {user_id: timestamp} - время последнего приветствия
)

DATA = [INITIALIZED_USERS]


def get_json(path: str, default: dict | list | None):
    # Словари пользователей имеют динамические ключи, миграция схемы не нужна.
    return read_settings(path, default, need_restore=False)


def set_json(path: str, new: dict | list):
    write_settings(path, new)


class Data:
    
    @staticmethod
    def get(name: str, data: list[DataFile] = DATA) -> dict | None:
        try: 
            file = [file for file in data if file.name == name][0]
            return get_json(file.path, file.default)
        except (IndexError, TypeError): return None

    @staticmethod
    def set(name: str, new: list | dict, data: list[DataFile] = DATA):
        try: 
            file = [file for file in data if file.name == name][0]
            set_json(file.path, new)
        except (IndexError, TypeError, OSError) as e:
            logger.warning(f"Не удалось сохранить данные '{name}': {e}")