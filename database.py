import sqlite3
import uuid
from typing import List
from models import SeatAlreadyReservedError

DB_PATH = "cinema.db"


def get_db_connection():
    """Returnează o conexiune la baza de date SQLite."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """Inițializează tabelele pentru rezervări și locuri dacă nu există deja."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        
        # Tabelul pentru rezervări
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS reservations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT UNIQUE NOT NULL,
                movie_title TEXT NOT NULL,
                showtime TEXT NOT NULL,
                customer_name TEXT NOT NULL,
                total_price REAL NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        # Tabelul pentru locurile rezervate (cu constrângere UNIQUE per proiecție și loc)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS reserved_seats (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                reservation_id INTEGER,
                movie_title TEXT NOT NULL,
                showtime TEXT NOT NULL,
                seat_code TEXT NOT NULL,
                seat_row TEXT NOT NULL,
                seat_col INTEGER NOT NULL,
                UNIQUE(movie_title, showtime, seat_code),
                FOREIGN KEY(reservation_id) REFERENCES reservations(id) ON DELETE CASCADE
            )
        """)
        conn.commit()


def get_occupied_seats(movie_title: str, showtime: str) -> List[str]:
    """Returnează lista codurilor de locuri ocupate (ex: ['A1', 'C3']) pentru un film și o oră anume."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT seat_code FROM reserved_seats
            WHERE movie_title = ? AND showtime = ?
        """, (movie_title, showtime))
        rows = cursor.fetchall()
        return [row["seat_code"] for row in rows]


def reserve_seats(movie_title: str, showtime: str, seats: List[str], customer_name: str = "Client", total_price: float = 0.0) -> dict:
    """
    Înregistrează o rezervare pentru locurile alese.
    Aruncă SeatAlreadyReservedError dacă vreunul dintre locuri este deja rezervat.
    """
    if not seats:
        raise ValueError("Trebuie să selectezi cel puțin un loc.")

    with get_db_connection() as conn:
        cursor = conn.cursor()

        # 1. Verificăm dacă vreunul dintre locuri este deja ocupat pentru această proiecție
        placeholders = ",".join(["?"] * len(seats))
        query = f"""
            SELECT seat_code FROM reserved_seats
            WHERE movie_title = ? AND showtime = ? AND seat_code IN ({placeholders})
        """
        cursor.execute(query, [movie_title, showtime] + seats)
        already_taken = [row["seat_code"] for row in cursor.fetchall()]

        if already_taken:
            raise SeatAlreadyReservedError(
                f"Locul/locurile {', '.join(already_taken)} sunt deja ocupate pentru această proiecție!"
            )

        # 2. Generăm codul unic de rezervare
        res_code = f"RES-{uuid.uuid4().hex[:6].upper()}"

        cursor.execute("""
            INSERT INTO reservations (code, movie_title, showtime, customer_name, total_price)
            VALUES (?, ?, ?, ?, ?)
        """, (res_code, movie_title, showtime, customer_name, total_price))

        reservation_id = cursor.lastrowid

        # 3. Inserăm fiecare loc în reserved_seats
        for seat in seats:
            row_letter = seat[0]
            col_number = int(seat[1:]) if seat[1:].isdigit() else 0

            cursor.execute("""
                INSERT INTO reserved_seats (reservation_id, movie_title, showtime, seat_code, seat_row, seat_col)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (reservation_id, movie_title, showtime, seat, row_letter, col_number))

        conn.commit()

        return {
            "reservation_code": res_code,
            "movie_title": movie_title,
            "showtime": showtime,
            "seats": seats,
            "customer_name": customer_name,
            "total_price": total_price
        }
