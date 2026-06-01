from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.domain.entities import User
from app.domain.ports import UserRepository
from app.infrastructure.db.mappers import map_user
from app.infrastructure.db.models import UserModel


class SqlAlchemyUserRepository(UserRepository):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self.session_factory = session_factory

    async def get_or_create_by_telegram_id(self, telegram_id: int) -> User:
        async with self.session_factory() as session:
            statement = (
                insert(UserModel)
                .values(telegram_id=telegram_id)
                .on_conflict_do_update(
                    index_elements=[UserModel.telegram_id],
                    set_={"telegram_id": telegram_id},
                )
                .returning(UserModel)
            )
            result = await session.execute(statement)
            await session.commit()
            return map_user(result.scalar_one())


PgUserRepository = SqlAlchemyUserRepository
