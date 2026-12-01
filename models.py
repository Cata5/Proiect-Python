from datetime import datetime


class SeatAlreadyReservedError(Exception):
    """Excepție aruncată când un loc este deja rezervat pentru o anumită proiecție."""
    pass


class HallOverlapError(Exception):
    """Excepție aruncată când două proiecții se suprapun ca interval orar în aceeași sală."""
    pass


class Sala:
    """Reprezintă o sală de cinema cu configurația de locuri și programul pe zile fără suprapuneri."""

    def __init__(
        self,
        id: int,
        name: str,
        screen_type: str = "Standard",
        rows: list = None,
        cols: int = 8,
        vip_rows: list = None,
    ):
        self.id = id
        self.name = name
        self.screen_type = screen_type
        self.rows = rows if rows is not None else ["A", "B", "C", "D", "E", "F"]
        self.cols = cols
        self.vip_rows = vip_rows if vip_rows is not None else ["D", "E"]
        self.capacity = len(self.rows) * self.cols
        # { "YYYY-MM-DD": [ { "start_time", "end_time", "start_minutes", "end_minutes", ... } ] }
        self.schedule = {}

    @staticmethod
    def time_to_minutes(time_str: str) -> int:
        """Convertește o oră 'HH:MM' în minute de la miezul nopții."""
        parts = time_str.strip().split(":")
        return int(parts[0]) * 60 + int(parts[1])

    @staticmethod
    def minutes_to_time(minutes: int) -> str:
        """Convertește minutele în format 'HH:MM'."""
        hours = (minutes // 60) % 24
        mins = minutes % 60
        return f"{hours:02d}:{mins:02d}"

    def is_available(
        self,
        date_str: str,
        start_time: str,
        duration_minutes: int = 120,
        buffer_minutes: int = 15,
    ) -> bool:
        """
        Verifică dacă sala este liberă în ziua respectivă pentru intervalul
        [start_time, start_time + duration_minutes + buffer_minutes).
        Două filme în intervale orare care se suprapun nu pot fi în aceeași sală.
        """
        start_min = self.time_to_minutes(start_time)
        end_min = start_min + duration_minutes + buffer_minutes

        for screening in self.schedule.get(date_str, []):
            existing_start = screening["start_minutes"]
            existing_end = screening["end_minutes"] + screening.get("buffer_minutes", buffer_minutes)
            if start_min < existing_end and existing_start < end_min:
                return False
        return True

    def add_screening(
        self,
        date_str: str,
        start_time: str,
        movie_id: int,
        movie_title: str,
        duration_minutes: int = 120,
        buffer_minutes: int = 15,
    ) -> dict:
        """Adaugă o proiecție în sală dacă nu există suprapuneri de interval orar."""
        if not self.is_available(date_str, start_time, duration_minutes, buffer_minutes):
            raise HallOverlapError(
                f"{self.name} are deja o proiecție care se suprapune cu {start_time} pe {date_str}."
            )

        start_min = self.time_to_minutes(start_time)
        end_min = start_min + duration_minutes
        screening = {
            "date": date_str,
            "start_time": start_time,
            "end_time": self.minutes_to_time(end_min),
            "start_minutes": start_min,
            "end_minutes": end_min,
            "duration_minutes": duration_minutes,
            "buffer_minutes": buffer_minutes,
            "movie_id": movie_id,
            "movie_title": movie_title,
            "hall_id": self.id,
            "hall_name": self.name,
            "hall_type": self.screen_type,
        }
        day_list = self.schedule.setdefault(date_str, [])
        day_list.append(screening)
        day_list.sort(key=lambda s: s["start_minutes"])
        return screening

    def get_schedule_for_date(self, date_str: str, after_dt: datetime = None) -> list:
        """Returnează proiecțiile sălii pentru o zi, opțional filtrate după ora curentă."""
        screenings = self.schedule.get(date_str, [])
        if after_dt is None:
            return list(screenings)

        filtered = []
        target_date = datetime.strptime(date_str, "%Y-%m-%d").date()
        for s in screenings:
            screening_dt = datetime.combine(
                target_date,
                datetime.strptime(s["start_time"], "%H:%M").time(),
            )
            if screening_dt > after_dt:
                filtered.append(s)
        return filtered

    def to_dict(self) -> dict:
        """Convertește sala în dicționar pentru API și template-uri."""
        vip_cols = [3, 4, 5, 6] if self.cols >= 6 else list(range(1, self.cols + 1))
        return {
            "id": self.id,
            "name": self.name,
            "screen_type": self.screen_type,
            "rows": self.rows,
            "cols": self.cols,
            "vip_rows": self.vip_rows,
            "vip_cols": vip_cols,
            "capacity": self.capacity,
        }


class Film:
    def __init__(
        self,
        id: int,
        title: str,
        overview: str,
        poster_url: str,
        rating: str,
        year: str,
        genres: list,
        showtimes: list,
        price: str,
        duration_minutes: int = 120,
    ):
        self.id = id
        self.title = title
        self.overview = overview
        self.poster_url = poster_url
        self.rating = rating
        self.year = year
        self.genres = genres
        self.showtimes = showtimes
        self.price = price
        self.duration_minutes = duration_minutes

    @property
    def runtime_formatted(self) -> str:
        hours = self.duration_minutes // 60
        mins = self.duration_minutes % 60
        return f"{hours}h {mins:02d}m"

    def to_dict(self):
        """Convertește obiectul în dicționar pentru a putea fi trimis ușor ca JSON sau în template-uri."""
        return {
            "id": self.id,
            "title": self.title,
            "overview": self.overview,
            "poster_url": self.poster_url,
            "rating": self.rating,
            "year": self.year,
            "genres": self.genres,
            "showtimes": self.showtimes,
            "price": self.price,
            "duration_minutes": self.duration_minutes,
            "runtime": self.runtime_formatted,
        }
