from app.db import DB

def apply():
    with DB() as db:
        db.conn.execute("CREATE INDEX IF NOT EXISTS dz3_specialist_service ON specialists(service_id,id)")
        db.conn.execute("CREATE INDEX IF NOT EXISTS dz3_slots_specialist_start ON slots(specialist_id,starts_at,id)")
        db.conn.execute("CREATE INDEX IF NOT EXISTS dz3_booked_interval ON appointments(specialist_id, starts_at, ends_at) WHERE status='booked'")
        db.conn.execute("ANALYZE")
    print("karina_plokhuta: индексы созданы, статистика обновлена")

if __name__ == '__main__':
    apply()
