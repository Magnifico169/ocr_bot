from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine


class Postgres:
    def __init__(self, engine: AsyncEngine, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self.engine = engine
        self.session_factory = session_factory

    @classmethod
    async def create(cls, dsn: str) -> "Postgres":
        async_dsn = dsn.replace("postgresql://", "postgresql+asyncpg://", 1)
        engine = create_async_engine(async_dsn, pool_pre_ping=True)
        session_factory = async_sessionmaker(engine, expire_on_commit=False)
        return cls(engine, session_factory)

    async def close(self) -> None:
        await self.engine.dispose()
