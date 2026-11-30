import pathlib
import zipfile


BASE_DIR = pathlib.Path(__file__).resolve().parent
SOURCE_DIR = BASE_DIR / "extracted_osu_maps"
OUTPUT_FILE = BASE_DIR / "osu_maps.zip"


def main() -> None:
    if not SOURCE_DIR.is_dir():
        raise FileNotFoundError(f"Папка с картами не найдена: {SOURCE_DIR}")

    osu_files = sorted(SOURCE_DIR.rglob("*.osu"))

    with zipfile.ZipFile(
        OUTPUT_FILE, "w", compression=zipfile.ZIP_DEFLATED
    ) as archive:
        for osu_file in osu_files:
            archive.write(osu_file, arcname=osu_file.relative_to(SOURCE_DIR))

    print(f"Упаковано .osu файлов: {len(osu_files)}")
    print(f"Архив сохранён: {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
