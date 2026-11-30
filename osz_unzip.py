import pathlib
import zipfile

# Путь к папке, куда Реддит-инструмент выгрузил твои .osz файлы
osz_dir = pathlib.Path("./lazerexport")
output_dir = pathlib.Path("./extracted_osu_maps")
output_dir.mkdir(exist_ok=True)

print("Распаковываем архивы мапсетов...")

for osz_file in osz_dir.glob("*.osz"):
    try:
        # Создаем папку для конкретной песни
        song_folder = output_dir / osz_file.stem
        song_folder.mkdir(exist_ok=True)
        
        # Открываем как стандартный ZIP-архив
        with zipfile.ZipFile(osz_file, 'r') as archive:
            archive.extractall(song_folder)
            
    except Exception as e:
        print(f"Ошибка при распаковке {osz_file.name}: {e}")

print(f"Готово! Все карты и MP3-файлы распакованы в папку: {output_dir.resolve()}")