from __future__ import annotations

import csv
import datetime
import hashlib
import pathlib

from osrparse import GameMode, Replay
import rosu_pp_py as rosu

from osu_beatmap_features import parse_beatmap_features, read_beatmap_metadata


def calculate_accuracy(r: Replay) -> float:
    """Расчет Accuracy (в процентах) для osu!std."""
    total_hits = r.count_300 + r.count_100 + r.count_50 + r.count_miss
    if total_hits == 0:
        return 0.0
    val = (300 * r.count_300 + 100 * r.count_100 + 50 * r.count_50) / (300 * total_hits)
    return round(val * 100, 2)


def safe_get(
    obj, attr_name, default=0.0, round_digits: int | None = None
):
    """Безопасно извлекает атрибут из объекта rosu-pp, обрабатывая None и отсутствие атрибута."""
    val = getattr(obj, attr_name, default)
    if val is None:
        val = default
    if round_digits is not None and isinstance(val, (int, float)):
        return round(float(val), round_digits)
    return val


def get_beatmap_hashes(osu_folder: pathlib.Path) -> dict[str, pathlib.Path]:
    """Сканирует папку с .osu картами и индексирует их по MD5 хэшу."""
    hash_map = {}
    print(f"Индексация .osu файлов в '{osu_folder}'...")
    for osu_file in osu_folder.rglob("*.osu"):
        try:
            content = osu_file.read_bytes()
            md5_hash = hashlib.md5(content).hexdigest()
            hash_map[md5_hash] = osu_file
        except Exception as e:
            print(f"[WARN] Не удалось прочитать карту {osu_file.name}: {e}")
    print(f"Индексировано уникальных карт: {len(hash_map)}")
    return hash_map


def process_all_replays(replay_dir: str, osu_dir: str, output_csv: str):
    replay_path = pathlib.Path(replay_dir)
    osu_path = pathlib.Path(osu_dir)

    if not replay_path.exists():
        print(f"[ERROR] Папка с реплеями не найдена: {replay_dir}")
        return

    if not osu_path.exists():
        print(f"[ERROR] Папка с картами не найдена: {osu_dir}")
        return

    # 1. Индексируем карты по MD5 хэшу
    map_index = get_beatmap_hashes(osu_path)

    # 2. Список полей для CSV (включая новые структурные фичи карты)
    headers = [
        "timestamp_utc",      # Время игры (ISO)
        "username",           # Ник игрока
        "song_artist",        # Исполнитель
        "song_title",         # Название трека
        "difficulty_name",    # Сложность карты
        "creator",            # Маппер
        "beatmap_hash",       # MD5 хэш карты
        "score",              # Очки
        "accuracy",           # Аккуратность %
        "pp",                 # PP с учетом модов и сэйва
        "stars",              # Star Rating (с учетом модов)
        
        # Составляющие сложности (Aim / Speed / Flashlight / Slider Factor)
        "aim",
        "speed",
        "flashlight",
        "slider_factor",
        
        # Комбо и объекты карты
        "max_combo",          # Комбо игрока
        "max_map_combo",      # Максимальное комбо карты
        "n_circles",          # Кол-во нот/кружков
        "n_sliders",          # Кол-во слайдеров
        "n_spinners",         # Кол-во спиннеров
        
        # Параметры карты (с учетом модов: HR/DT/EZ и т.д.)
        "ar",
        "cs",
        "od",
        "hp",
        
        # Хит-окна (Great / Ok / Meh)
        "great_hit_window",
        "ok_hit_window",
        "meh_hit_window",

        # Новые структурные фичи из .osu файла
        "map_duration",         # Активная длина карты в секундах
        "rhythm_complexity",    # Изменчивость музыкального размера (взвешенное std)
        "dominant_meter",       # Числитель размера, преобладающего по длительности
        "kiai_duration_percent",# % времени карты в Kiai
        "kiai_density_ratio",   # Плотность нот в Kiai к остальной карте; пусто без сравнения
        "kiai_spacing_ratio",   # Дистанция прыжков в Kiai к остальной карте; пусто без сравнения
        
        # Результаты попаданий из реплея
        "mods",               # Битовая маска модов
        "n300",
        "n100",
        "n50",
        "n_miss"
    ]

    records = []
    replays_list = list(replay_path.rglob("*.osr"))
    print(f"Найдено реплеев для обработки: {len(replays_list)}")
    skipped_non_standard = 0

    for replay_file in replays_list:
        try:
            # Парсинг .osr
            r = Replay.from_path(str(replay_file))

            if r.mode != GameMode.STD:
                skipped_non_standard += 1
                continue

            # Поиск карты по хэшу
            beatmap_file = map_index.get(r.beatmap_hash)
            if not beatmap_file:
                print(f"[WARN] Карта с хэшем {r.beatmap_hash} не найдена для {replay_file.name}")
                continue

            # Парсинг карты в rosu-pp и сбор кастомных фич из файла
            beatmap = rosu.Beatmap(path=str(beatmap_file))
            metadata = read_beatmap_metadata(beatmap_file)
            osu_features = parse_beatmap_features(beatmap_file)

            # Настройка калькулятора производительности
            mods_int = int(r.mods)
            map_attributes_builder = rosu.BeatmapAttributesBuilder()
            map_attributes_builder.set_map(beatmap)
            map_attributes_builder.set_mods(mods_int)
            map_attributes = map_attributes_builder.build()

            perf = rosu.Performance(
                combo=r.max_combo,
                misses=r.count_miss,
                mods=mods_int,
                n300=r.count_300,
                n100=r.count_100,
                n50=r.count_50,
                n_geki=r.count_geki,
                n_katu=r.count_katu,
            )
            res = perf.calculate(beatmap)
            diff = res.difficulty

            # Форматирование времени
            ts_str = ""
            if isinstance(r.timestamp, datetime.datetime):
                ts_str = r.timestamp.isoformat()
            else:
                ts_str = str(r.timestamp)

            row = {
                "timestamp_utc": ts_str,
                "username": r.username,
                "song_artist": metadata.get("artist", ""),
                "song_title": metadata.get("title", ""),
                "difficulty_name": metadata.get("version", ""),
                "creator": metadata.get("creator", ""),
                "beatmap_hash": r.beatmap_hash,
                "score": r.score,
                "accuracy": calculate_accuracy(r),
                "pp": safe_get(res, "pp", 0.0, round_digits=2),
                "stars": safe_get(diff, "stars", 0.0, round_digits=2),
                
                # Детали сложности
                "aim": safe_get(diff, "aim", 0.0, round_digits=3),
                "speed": safe_get(diff, "speed", 0.0, round_digits=3),
                "flashlight": safe_get(diff, "flashlight", 0.0, round_digits=3),
                "slider_factor": safe_get(diff, "slider_factor", 0.0, round_digits=3),
                
                # Комбо и объекты
                "max_combo": r.max_combo,
                "max_map_combo": safe_get(diff, "max_combo", 0),
                "n_circles": safe_get(diff, "n_circles", 0),
                "n_sliders": safe_get(diff, "n_sliders", 0),
                "n_spinners": safe_get(diff, "n_spinners", 0),
                
                # Характеристики карты
                "ar": round(map_attributes.ar, 2),
                "cs": round(map_attributes.cs, 2),
                "od": round(map_attributes.od, 2),
                "hp": round(map_attributes.hp, 2),
                
                # Хит-окна
                "great_hit_window": safe_get(diff, "great_hit_window", 0.0, round_digits=1),
                "ok_hit_window": safe_get(diff, "ok_hit_window", 0.0, round_digits=1),
                "meh_hit_window": safe_get(diff, "meh_hit_window", 0.0, round_digits=1),

                # Новые фичи из парсера .osu
                **osu_features,
                
                # Метрики реплея
                "mods": mods_int,
                "n300": r.count_300,
                "n100": r.count_100,
                "n50": r.count_50,
                "n_miss": r.count_miss,
            }
            records.append(row)

        except Exception as e:
            print(f"[ERROR] Не удалось обработать {replay_file.name}: {e}")

    # 3. Сохранение в CSV
    with open(output_csv, mode="w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=headers)
        writer.writeheader()
        writer.writerows(records)

    print(f"\nГотово! Успешно обработано скоров: {len(records)} из {len(replays_list)}.")
    print(f"Пропущено скоров не из osu!standard: {skipped_non_standard}.")
    print(f"Файл сохранен по пути: {output_csv}")


if __name__ == "__main__":
    REPLAY_DIRECTORY = "./replay"
    OSU_MAPS_DIRECTORY = "./extracted_osu_maps"
    OUTPUT_CSV_PATH = "osu_scores_dataset.csv"

    process_all_replays(REPLAY_DIRECTORY, OSU_MAPS_DIRECTORY, OUTPUT_CSV_PATH)