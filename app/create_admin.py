"""Create an administrator, like createsuperuser in Django.

Run: uv run python -m app.create_admin
"""

from getpass import getpass

from pydantic import EmailStr, TypeAdapter
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import hasher
from app.database import SessionLocal
from app.models import User, UserRole

MIN_PASSWORD_LENGTH = 12


def create_admin(db: Session, email: str, password: str) -> User:
    email = TypeAdapter(EmailStr).validate_python(email).lower()
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Пароль короче {MIN_PASSWORD_LENGTH} символов")
    if db.scalar(select(User).where(User.email == email)):
        raise ValueError("Такой пользователь уже есть")

    user = User(email=email, password_hash=hasher.hash(password), role=UserRole.ADMIN)
    db.add(user)
    db.commit()
    return user


def main() -> None:
    email = input("Почта: ")
    password = getpass("Пароль (не виден при вводе): ")
    if password != getpass("Пароль ещё раз: "):
        raise SystemExit("Пароли не совпали")

    with SessionLocal() as db:
        try:
            create_admin(db, email, password)
        except ValueError as error:
            raise SystemExit(f"Ошибка: {error}") from None
    print("Администратор создан.")


if __name__ == "__main__":
    main()
