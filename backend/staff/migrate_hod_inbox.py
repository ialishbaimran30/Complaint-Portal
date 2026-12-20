"""Create persistent HOD read state without changing existing cases/history."""
from auth import engine
from staff.models import HodComplaintRead


def migrate_connection(connection):
    HodComplaintRead.__table__.create(connection, checkfirst=True)


def migrate(bind=engine):
    with bind.begin() as connection:
        migrate_connection(connection)


if __name__ == "__main__":
    migrate()
    print("HOD inbox read-state schema ready. Existing records preserved.")
