import bisect
import math
import pathlib


def read_beatmap_metadata(osu_file: pathlib.Path) -> dict[str, str]:
    """Читает поля секции Metadata из .osu файла."""
    metadata = {}
    in_metadata = False

    for line in osu_file.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line.startswith("[") and line.endswith("]"):
            in_metadata = line == "[Metadata]"
            continue

        if in_metadata and line and not line.startswith("//"):
            key, separator, value = line.partition(":")
            if separator:
                metadata[key.strip().lower()] = value.strip()

    return metadata


def parse_beatmap_features(osu_file: pathlib.Path) -> dict:
    """Парсит длительность, музыкальный размер и Kiai из .osu файла."""
    timing_points = []
    hit_objects = []

    section = None
    for line in osu_file.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("//"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line
            continue

        if section == "[TimingPoints]":
            parts = line.split(",")
            if len(parts) >= 8:
                try:
                    time_val = float(parts[0])
                    meter_val = int(parts[2])
                    is_uninherited = bool(int(parts[6]))
                    effects = int(parts[7])
                    is_kiai = bool(effects & 1)
                    timing_points.append({
                        "time": time_val,
                        "meter": meter_val,
                        "is_uninherited": is_uninherited,
                        "is_kiai": is_kiai,
                    })
                except ValueError:
                    pass

        elif section == "[HitObjects]":
            parts = line.split(",")
            if len(parts) >= 3:
                try:
                    x = float(parts[0])
                    y = float(parts[1])
                    time_val = float(parts[2])
                    hit_objects.append({"x": x, "y": y, "time": time_val})
                except ValueError:
                    pass

    features = {
        "map_duration": 0.0,
        "rhythm_complexity": 0.0,
        "dominant_meter": 4,
        "kiai_duration_percent": 0.0,
        "kiai_density_ratio": None,
        "kiai_spacing_ratio": None,
    }

    if not hit_objects:
        return features

    hit_objects.sort(key=lambda obj: obj["time"])
    first_time = hit_objects[0]["time"]
    last_time = hit_objects[-1]["time"]
    active_duration = max(1.0, (last_time - first_time) / 1000.0)
    features["map_duration"] = round(active_duration, 2)

    timing_points.sort(key=lambda item: item["time"])

    meter_points = [
        point
        for point in timing_points
        if point["is_uninherited"] and point["meter"] > 0
    ]
    current_meter = 4
    for point in meter_points:
        if point["time"] > first_time:
            break
        current_meter = point["meter"]

    meter_segments = []
    segment_start = first_time
    for point in meter_points:
        if point["time"] <= first_time:
            continue
        if point["time"] >= last_time:
            break
        if point["time"] > segment_start:
            meter_segments.append((segment_start, point["time"], current_meter))
        segment_start = point["time"]
        current_meter = point["meter"]

    if last_time > segment_start:
        meter_segments.append((segment_start, last_time, current_meter))

    meter_durations = {}
    for start, end, meter in meter_segments:
        meter_durations[meter] = meter_durations.get(meter, 0.0) + end - start

    if meter_durations:
        features["dominant_meter"] = max(
            meter_durations, key=lambda meter: meter_durations[meter]
        )
        total_meter_duration = sum(meter_durations.values())
        mean_meter = sum(
            meter * duration for meter, duration in meter_durations.items()
        ) / total_meter_duration
        meter_variance = sum(
            duration * (meter - mean_meter) ** 2
            for meter, duration in meter_durations.items()
        ) / total_meter_duration
        features["rhythm_complexity"] = round(math.sqrt(meter_variance), 2)
    else:
        features["dominant_meter"] = current_meter

    kiai_ranges = []
    current_state = False
    for point in timing_points:
        if point["time"] > first_time:
            break
        current_state = point["is_kiai"]
    segment_start = first_time

    for point in timing_points:
        time = point["time"]
        if time <= first_time:
            continue
        if time > last_time:
            break
        if point["is_kiai"] != current_state:
            if current_state and time > segment_start:
                kiai_ranges.append((segment_start, time))
            current_state = point["is_kiai"]
            segment_start = time

    if current_state and last_time > segment_start:
        kiai_ranges.append((segment_start, last_time))

    total_kiai_ms = sum(max(0.0, end - start) for start, end in kiai_ranges)
    total_map_ms = max(1.0, last_time - first_time)
    features["kiai_duration_percent"] = round(
        (total_kiai_ms / total_map_ms) * 100, 2
    )

    timing_point_times = [point["time"] for point in timing_points]

    def in_kiai(time):
        index = bisect.bisect_right(timing_point_times, time) - 1
        return index >= 0 and timing_points[index]["is_kiai"]

    kiai_objects = [obj for obj in hit_objects if in_kiai(obj["time"])]
    non_kiai_objects = [obj for obj in hit_objects if not in_kiai(obj["time"])]

    kiai_dur_sec = total_kiai_ms / 1000.0
    non_kiai_dur_sec = max(0.0, total_map_ms - total_kiai_ms) / 1000.0

    if kiai_dur_sec > 0 and non_kiai_dur_sec > 0:
        kiai_density = len(kiai_objects) / kiai_dur_sec
        non_kiai_density = len(non_kiai_objects) / non_kiai_dur_sec
        if non_kiai_density > 0:
            features["kiai_density_ratio"] = round(
                kiai_density / non_kiai_density, 2
            )

    def get_avg_spacing(objects):
        if len(objects) < 2:
            return None
        distances = []
        for index in range(1, len(objects)):
            dx = objects[index]["x"] - objects[index - 1]["x"]
            dy = objects[index]["y"] - objects[index - 1]["y"]
            distances.append(math.sqrt(dx * dx + dy * dy))
        return sum(distances) / len(distances)

    kiai_spacing = get_avg_spacing(kiai_objects)
    non_kiai_spacing = get_avg_spacing(non_kiai_objects)

    if (
        kiai_spacing is not None
        and non_kiai_spacing is not None
        and non_kiai_spacing > 0
    ):
        features["kiai_spacing_ratio"] = round(
            kiai_spacing / non_kiai_spacing, 2
        )

    return features
