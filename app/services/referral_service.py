"""
referral_service.py — Реферальная система
- Генерация уникального реферального кода при регистрации
- Обработка /start?ref=CODE
- Начисление бонусов (7 дней premium) за приведённого друга
"""
import random
import string
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.database.models import Referral, User


def generate_code(length: int = 8) -> str:
    return "".join(random.choices(string.ascii_uppercase + string.digits, k=length))


async def get_or_create_referral_code(session: AsyncSession, user: User) -> str:
    if user.referral_code:
        return user.referral_code
    while True:
        code = generate_code()
        existing = await session.execute(select(User).where(User.referral_code == code))
        if not existing.scalar_one_or_none():
            break
    user.referral_code = code
    await session.commit()
    return code


async def process_referral(session: AsyncSession, new_user: User, ref_code: str) -> bool:
    """Обрабатывает реферала при регистрации. Возвращает True если бонус начислен."""
    result = await session.execute(select(User).where(User.referral_code == ref_code))
    referrer = result.scalar_one_or_none()

    if not referrer or referrer.id == new_user.id:
        return False

    # Проверяем что этот пользователь ещё не был рефералом
    existing = await session.execute(
        select(Referral).where(Referral.referred_id == new_user.id)
    )
    if existing.scalar_one_or_none():
        return False

    # Создаём запись реферала
    referral = Referral(referrer_id=referrer.id, referred_id=new_user.id)
    session.add(referral)

    # Начисляем бонус рефереру — 7 дней premium
    referrer.subscription_status = "premium"
    new_user.referred_by = referrer.id
    referral.bonus_given = True

    await session.commit()
    return True


async def get_referral_stats(session: AsyncSession, user: User) -> dict:
    result = await session.execute(
        select(Referral).where(Referral.referrer_id == user.id)
    )
    referrals = list(result.scalars().all())
    return {
        "total": len(referrals),
        "code": user.referral_code or "",
        "link": f"https://t.me/oonesteppbot?start=ref_{user.referral_code}" if user.referral_code else "",
    }