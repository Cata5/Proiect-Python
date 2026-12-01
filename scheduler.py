import random
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

from models import Sala

BUFFER_MINUTES = 15
NUM_DAYS = 7

TIME_BUCKETS = [
    ["11:30", "12:45", "14:00"],
    ["15:15", "16:30", "17:45", "19:00"],
    ["20:15", "21:30", "22:30"],
]
ALL_TIME_SLOTS = [slot for bucket in TIME_BUCKETS for slot in bucket]

WEEKDAY_SHORT = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def create_default_halls() -> List[Sala]:
    """Creează lista de săli disponibile în cinematograf."""
    return [
        Sala(1, "Sala 1", "IMAX Laser", ["A", "B", "C", "D", "E", "F"], 8, ["D", "E"]),
        Sala(2, "Sala 2", "Dolby Atmos", ["A", "B", "C", "D", "E", "F"], 8, ["D", "E"]),
        Sala(3, "Sala 3", "VIP Lounge", ["A", "B", "C", "D"], 8, ["B", "C", "D"]),
        Sala(4, "Sala 4", "3D Digital", ["A", "B", "C", "D", "E", "F"], 8, ["D", "E"]),
        Sala(5, "Sala 5", "ScreenX", ["A", "B", "C", "D", "E"], 8, ["C", "D"]),
        Sala(6, "Sala 6", "Standard", ["A", "B", "C", "D", "E", "F"], 8, ["D", "E"]),
        Sala(7, "Sala 7", "Standard", ["A", "B", "C", "D", "E"], 8, ["D"]),
        Sala(8, "Sala 8", "Premiere", ["A", "B", "C", "D", "E", "F"], 8, ["D", "E"]),
    ]


def get_movie_duration(movie: dict) -> int:
    """Returnează durata filmului în minute (deterministă dacă lipsește din JSON)."""
    if isinstance(movie.get("duration_minutes"), int) and movie["duration_minutes"] > 0:
        return movie["duration_minutes"]
    movie_id = int(movie.get("id") or 0)
    return 105 + (movie_id % 4) * 10


def format_runtime(duration_minutes: int) -> str:
    """Formatează durata în format 'Xh YYm'."""
    return f"{duration_minutes // 60}h {duration_minutes % 60:02d}m"


def _movies_do_not_self_overlap(assigned_starts: List[int], candidate_min: int, duration: int) -> bool:
    """Evită ca același film să aibă două proiecții care se suprapun între ele."""
    needed_gap = duration + BUFFER_MINUTES
    return all(abs(candidate_min - prev_min) >= needed_gap for prev_min in assigned_starts)


def _schedule_single_day(movies: List[dict], halls: List[Sala], date_str: str) -> Dict[int, List[dict]]:
    """
    Generează determinist programul pentru o zi `date_str` astfel încât:
    - toate filmele din același interval orar să fie în săli diferite
    - nicio sală să nu aibă proiecții care se suprapun
    """
    rng = random.Random(f"CinemaWorld-{date_str}")
    movie_screenings: Dict[int, List[dict]] = {}

    # Stabilim o ordine deterministă a filmelor pe zi pentru distribuție echilibrată în săli
    indexed_movies = list(enumerate(movies))
    rng.shuffle(indexed_movies)

    for _, movie in indexed_movies:
        movie_id = int(movie.get("id") or 0)
        movie_title = movie.get("title", "Unknown")
        duration = get_movie_duration(movie)
        assigned_starts: List[int] = []
        chosen: List[dict] = []

        # Încercăm câte un slot din fiecare interval al zilei (dimineață, după-amiază, seară)
        for bucket in TIME_BUCKETS:
            candidates = list(bucket)
            rng.shuffle(candidates)
            placed = False

            for time_str in candidates:
                start_min = Sala.time_to_minutes(time_str)
                if not _movies_do_not_self_overlap(assigned_starts, start_min, duration):
                    continue

                hall_order = list(halls)
                rng.shuffle(hall_order)
                for hall in hall_order:
                    if hall.is_available(date_str, time_str, duration, BUFFER_MINUTES):
                        screening = hall.add_screening(
                            date_str=date_str,
                            start_time=time_str,
                            movie_id=movie_id,
                            movie_title=movie_title,
                            duration_minutes=duration,
                            buffer_minutes=BUFFER_MINUTES,
                        )
                        assigned_starts.append(start_min)
                        chosen.append(screening)
                        placed = True
                        break

                if placed:
                    break

            # Fallback pe orice alt slot liber din zi dacă bucket-ul principal era plin
            if not placed:
                fallback_slots = list(ALL_TIME_SLOTS)
                rng.shuffle(fallback_slots)
                for time_str in fallback_slots:
                    start_min = Sala.time_to_minutes(time_str)
                    if not _movies_do_not_self_overlap(assigned_starts, start_min, duration):
                        continue

                    hall_order = list(halls)
                    rng.shuffle(hall_order)
                    for hall in hall_order:
                        if hall.is_available(date_str, time_str, duration, BUFFER_MINUTES):
                            screening = hall.add_screening(
                                date_str=date_str,
                                start_time=time_str,
                                movie_id=movie_id,
                                movie_title=movie_title,
                                duration_minutes=duration,
                                buffer_minutes=BUFFER_MINUTES,
                            )
                            assigned_starts.append(start_min)
                            chosen.append(screening)
                            placed = True
                            break
                    if placed:
                        break

        chosen.sort(key=lambda s: s["start_minutes"])
        movie_screenings[movie_id] = chosen

    return movie_screenings


def build_cinema_schedule(
    movies: List[dict],
    num_days: int = NUM_DAYS,
    now: Optional[datetime] = None,
) -> dict:
    """
    Construiește programul complet pe zile (începând întotdeauna cu ziua de azi) și pe săli,
    filtrând pentru ziua curentă doar orele care nu au trecut încă.
    """
    current_dt = now or datetime.now()
    today = current_dt.date()
    halls = create_default_halls()

    days = []
    # { movie_id: { date_str: [screening, ...] } }
    movie_schedule_map: Dict[int, Dict[str, List[dict]]] = {
        int(m.get("id") or idx): {} for idx, m in enumerate(movies)
    }
    # { date_str: [ { hall..., screenings: [...] }, ... ] }
    hall_schedule_by_day: Dict[str, List[dict]] = {}

    for offset in range(num_days):
        target_date = today + timedelta(days=offset)
        date_str = target_date.strftime("%Y-%m-%d")

        if offset == 0:
            label = "Today"
        elif offset == 1:
            label = "Tomorrow"
        else:
            label = WEEKDAY_SHORT[target_date.weekday()]

        sublabel = target_date.strftime("%d %b")
        days.append({
            "date": date_str,
            "label": label,
            "sublabel": sublabel,
            "is_today": offset == 0,
        })

        # 1. Generăm programul determinist al întregii zile (fără suprapuneri în săli)
        raw_movie_day = _schedule_single_day(movies, halls, date_str)

        # 2. Pentru ziua de azi, păstrăm DOAR orele care mai există (start_time > ora curentă)
        after_filter = current_dt if offset == 0 else None

        for movie_id, screenings in raw_movie_day.items():
            if after_filter is not None:
                visible = [
                    s for s in screenings
                    if datetime.combine(
                        target_date,
                        datetime.strptime(s["start_time"], "%H:%M").time(),
                    ) > after_filter
                ]
            else:
                visible = list(screenings)
            movie_schedule_map[movie_id][date_str] = visible

        hall_schedule_by_day[date_str] = [
            {
                **hall.to_dict(),
                "screenings": hall.get_schedule_for_date(date_str, after_dt=after_filter),
            }
            for hall in halls
        ]

    # Îmbogățim copiile filmelor cu runtime și programul pe zile
    enriched_movies = []
    for idx, movie in enumerate(movies):
        movie_id = int(movie.get("id") or idx)
        duration = get_movie_duration(movie)
        today_str = days[0]["date"]
        today_screenings = movie_schedule_map.get(movie_id, {}).get(today_str, [])

        enriched = dict(movie)
        enriched["duration_minutes"] = duration
        enriched["runtime"] = format_runtime(duration)
        enriched["schedule_by_day"] = movie_schedule_map.get(movie_id, {})
        enriched["showtimes"] = [s["start_time"] for s in today_screenings]
        enriched_movies.append(enriched)

    return {
        "generated_at": current_dt.strftime("%Y-%m-%d %H:%M:%S"),
        "today": today.strftime("%Y-%m-%d"),
        "days": days,
        "halls": [h.to_dict() for h in halls],
        "halls_by_id": {h.id: h.to_dict() for h in halls},
        "hall_schedule_by_day": hall_schedule_by_day,
        "movies": enriched_movies,
    }


def validate_screening(
    movies: List[dict],
    show_date: str,
    showtime: str,
    hall_id: int,
    movie_title: Optional[str] = None,
    now: Optional[datetime] = None,
) -> Tuple[bool, str, Optional[dict]]:
    """
    Verifică dacă o proiecție (dată, oră, sală, film) este validă și nu a trecut deja.
    Returnează (is_valid, error_message, screening_or_none).
    """
    current_dt = now or datetime.now()
    try:
        screening_dt = datetime.strptime(f"{show_date} {showtime}", "%Y-%m-%d %H:%M")
    except ValueError:
        return False, "Format invalid pentru dată sau oră.", None

    if screening_dt.date() < current_dt.date():
        return False, "Nu poți rezerva bilete pentru o zi din trecut.", None

    if screening_dt <= current_dt:
        return False, "Această proiecție a început deja sau a trecut.", None

    schedule_data = build_cinema_schedule(movies, num_days=NUM_DAYS, now=current_dt)
    day_halls = schedule_data["hall_schedule_by_day"].get(show_date)
    if day_halls is None:
        return False, "Data selectată nu este în programul curent al cinematografului.", None

    for hall in day_halls:
        if hall["id"] == hall_id:
            for s in hall["screenings"]:
                if s["start_time"] == showtime and (movie_title is None or s["movie_title"] == movie_title):
                    return True, "", s

    return False, "Proiecția selectată nu a fost găsită în sala specificată.", None
