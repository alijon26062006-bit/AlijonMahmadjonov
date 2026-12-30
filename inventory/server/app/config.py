"""Настройки сервера. Всё из переменных окружения, секретов в коде нет."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from typing import Annotated

BASE = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SIA_", env_file=".env", extra="ignore")

    bot_token: str
    bot_username: str = ""              # без @, нужен для пригласительных ссылок
    app_url: str                        # https://домен мини-аппа
    webapp_short_name: str = ""         # если мини-апп заведён в BotFather через /newapp
    owner_ids: Annotated[frozenset[int], NoDecode] = frozenset()   # владельцы сети: видят все магазины

    database_url: str                   # роль приложения, на неё действует разделение магазинов
    admin_database_url: str = ""        # роль, которая применяет миграции
    db_pool: int = 10

    models_dir: Path = BASE.parent / "models"
    photos_dir: Path = BASE / "var" / "photos"
    web_dir: Path = BASE.parent / "web" / "dist"
    photo_days: int = 30                # сколько хранить фото спорных ценников
    server_vision: bool = True
    vision_threads: int = 2

    anthropic_api_key: str = ""         # необязательно: третий читатель для самых трудных ценников
    vision_model: str = "claude-sonnet-5-6"
    cloud_reads_per_store_day: int = 500
    snap_model: str = "claude-haiku-5-5"      # с ключом сканер работает через Claude: самая быстрая модель
    snap_second_model: str = "claude-sonnet-5-6"      # перечитывает то, в чём быстрая сомневается: почерк, блики. Пусто: выключено
    snaps_per_store_day: int = 30_000         # предохранитель для счёта Anthropic

    init_data_hours: int = 24
    timezone_default: str = "Asia/Almaty"
    run_jobs: bool = True

    @field_validator("owner_ids", mode="before")
    @classmethod
    def _ids(cls, v):
        if isinstance(v, str):
            return frozenset(int(x) for x in v.replace(";", ",").split(",") if x.strip())
        return v

    @field_validator("app_url")
    @classmethod
    def _url(cls, v: str) -> str:
        return v.rstrip("/")


@lru_cache
def settings() -> Settings:
    return Settings()
