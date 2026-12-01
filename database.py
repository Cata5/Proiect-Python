import sqlite3
import uuid
from datetime import datetime
from typing import List
from models import SeatAlreadyReservedError

DB_PATH = "cinema.db"


def get_db_connection():
    """Returnează o conexiune la baza de date SQLite."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _table_columns(cursor, table_name: str) -> set:
    cursor.execute(f"PRAGMA table_info({table_name})")
    return {row["name"] for row in cursor.fetchall()}


def _table_exists(cursor, table_name: str) -> bool:
    cursor.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    )
    return cursor.fetchone() is not None


def init_db():
    """Inițializează și migrează tabelele pentru rezervări pe zile și săli."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("PRAGMA foreign_keys = OFF")

        has_reservations = _table_exists(cursor, "reservations")
        has_reserved_seats = _table_exists(cursor, "reserved_seats")

        needs_migration = False
        if has_reservations and has_reserved_seats:
            res_cols = _table_columns(cursor, "reservations")
            seat_cols = _table_columns(cursor, "reserved_seats")
            if "show_date" not in res_cols or "hall_id" not in res_cols or "show_date" not in seat_cols or "hall_id" not in seat_cols:
                needs_migration = True

        if needs_migration:
            today_str = datetime.now().strftime("%Y-%m-%d")

            cursor.execute("""
                CREATE TABLE reservations_new (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    code TEXT UNIQUE NOT NULL,
                    movie_title TEXT NOT NULL,
                    show_date TEXT NOT NULL,
                    showtime TEXT NOT NULL,
                    hall_id INTEGER NOT NULL DEFAULT 1,
                    hall_name TEXT NOT NULL DEFAULT 'Sala 1',
                    customer_name TEXT NOT NULL,
                    total_price REAL NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            cursor.execute("""
                INSERT INTO reservations_new (id, code, movie_title, show_date, showtime, hall_id, hall_name, customer_name, total_price, created_at)
                SELECT id, code, movie_title, ?, showtime, 1, 'Sala 1', customer_name, total_price, created_at
                FROM reservations
            """, (today_str,))

            cursor.execute("""
                CREATE TABLE reserved_seats_new (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    reservation_id INTEGER,
                    movie_title TEXT NOT NULL,
                    show_date TEXT NOT NULL,
                    showtime TEXT NOT NULL,
                    hall_id INTEGER NOT NULL DEFAULT 1,
                    seat_code TEXT NOT NULL,
                    seat_row TEXT NOT NULL,
                    seat_col INTEGER NOT NULL,
                    UNIQUE(show_date, showtime, hall_id, seat_code),
                    FOREIGN KEY(reservation_id) REFERENCES reservations(id) ON DELETE CASCADE
                )
            """)

            cursor.execute("""
                INSERT OR IGNORE INTO reserved_seats_new (id, reservation_id, movie_title, show_date, showtime, hall_id, seat_code, seat_row, seat_col)
                SELECT id, reservation_id, movie_title, ?, showtime, 1, seat_code, seat_row, seat_col
                FROM reserved_seats
            """, (today_str,))

            cursor.execute("DROP TABLE reserved_seats")
            cursor.execute("DROP TABLE reservations")
            cursor.execute("ALTER TABLE reservations_new RENAME TO reservations")
            cursor.execute("ALTER TABLE reserved_seats_new RENAME TO reserved_seats")
        else:
            # Tabelul pentru rezervări
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS reservations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    code TEXT UNIQUE NOT NULL,
                    movie_title TEXT NOT NULL,
                    show_date TEXT NOT NULL,
                    showtime TEXT NOT NULL,
                    hall_id INTEGER NOT NULL DEFAULT 1,
                    hall_name TEXT NOT NULL DEFAULT 'Sala 1',
                    customer_name TEXT NOT NULL,
                    total_price REAL NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Tabelul pentru locurile rezervate (constrângere UNIQUE per zi, oră, sală și loc)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS reserved_seats (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    reservation_id INTEGER,
                    movie_title TEXT NOT NULL,
                    show_date TEXT NOT NULL,
                    showtime TEXT NOT NULL,
                    hall_id INTEGER NOT NULL DEFAULT 1,
                    seat_code TEXT NOT NULL,
                    seat_row TEXT NOT NULL,
                    seat_col INTEGER NOT NULL,
                    UNIQUE(show_date, showtime, hall_id, seat_code),
                    FOREIGN KEY(reservation_id) REFERENCES reservations(id) ON DELETE CASCADE
                )
            """)

        cursor.execute("PRAGMA foreign_keys = ON")
        conn.commit()


def get_occupied_seats(
    movie_title: str,
    showtime: str,
    show_date: str = "",
    hall_id: int = 1,
) -> List[str]:
    """Returnează lista codurilor de locuri ocupate pentru un film, zi, oră și sală."""
    target_date = show_date or datetime.now().strftime("%Y-%m-%d")
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT seat_code FROM reserved_seats
            WHERE movie_title = ? AND show_date = ? AND showtime = ? AND hall_id = ?
        """, (movie_title, target_date, showtime, hall_id))
        rows = cursor.fetchall()
        return [row["seat_code"] for row in rows]


def reserve_seats(
    movie_title: str,
    showtime: str,
    seats: List[str],
    customer_name: str = "Client",
    total_price: float = 0.0,
    show_date: str = "",
    hall_id: int = 1,
    hall_name: str = "Sala 1",
) -> dict:
    """
    Înregistrează o rezervare pentru locurile alese (per film, zi, oră și sală).
    Aruncă SeatAlreadyReservedError dacă vreunul dintre locuri este deja rezervat.
    """
    if not seats:
        raise ValueError("Trebuie să selectezi cel puțin un loc.")

    target_date = show_date or datetime.now().strftime("%Y-%m-%d")

    with get_db_connection() as conn:
        cursor = conn.cursor()

        # 1. Verificăm dacă vreunul dintre locuri este deja ocupat în sala respectivă la acea dată și oră
        placeholders = ",".join(["?"] * len(seats))
        query = f"""
            SELECT seat_code FROM reserved_seats
            WHERE show_date = ? AND showtime = ? AND hall_id = ? AND seat_code IN ({placeholders})
        """
        cursor.execute(query, [target_date, showtime, hall_id] + seats)
        already_taken = [row["seat_code"] for row in cursor.fetchall()]

        if already_taken:
            raise SeatAlreadyReservedError(
                f"Locul/locurile {', '.join(already_taken)} sunt deja ocupate pentru această proiecție!"
            )

        # 2. Generăm codul unic de rezervare
        res_code = f"RES-{uuid.uuid4().hex[:6].upper()}"

        cursor.execute("""
            INSERT INTO reservations (code, movie_title, show_date, showtime, hall_id, hall_name, customer_name, total_price)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (res_code, movie_title, target_date, showtime, hall_id, hall_name, customer_name, total_price))

        reservation_id = cursor.lastrowid

        # 3. Inserăm fiecare loc în reserved_seats
        for seat in seats:
            row_letter = seat[0]
            col_number = int(seat[1:]) if seat[1:].isdigit() else 0

            cursor.execute("""
                INSERT INTO reserved_seats (reservation_id, movie_title, show_date, showtime, hall_id, seat_code, seat_row, seat_col)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (reservation_id, movie_title, target_date, showtime, hall_id, seat, row_letter, col_number))

        conn.commit()

        return {
            "reservation_code": res_code,
            "movie_title": movie_title,
            "show_date": target_date,
            "showtime": showtime,
            "hall_id": hall_id,
            "hall_name": hall_name,
            "seats": seats,
            "customer_name": customer_name,
            "total_price": total_price
        }
