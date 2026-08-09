import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB

@compiles(JSONB, "sqlite")
def compile_jsonb_sqlite(element, compiler, **kw):
    return "JSON"

from app.database import Base
from app.dependencies import get_db
from app.main import create_app

# SQLite in-memory database for testing isolation
TEST_DATABASE_URL = "sqlite+aiosqlite:///:memory:"

engine = create_async_engine(TEST_DATABASE_URL)
TestingSessionLocal = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

@pytest_asyncio.fixture(autouse=True)
async def setup_db():
    """Initializes tables on startup and drops them on teardown for clean test state."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)

@pytest.fixture(autouse=True)
def fake_datahub(monkeypatch):
    """Keeps the suite off the network.

    The inventory import's commit step publishes to DataHub, so without this every
    test that commits an import would emit real entities into whatever instance
    DATAHUB_GMS_URL happens to point at. Autouse so no test can forget; tests that
    care about what was published take this fixture and assert on it.
    """
    from tests.fake_datahub import FakeDataHubClient

    client = FakeDataHubClient()
    monkeypatch.setattr(
        "app.services.datahub_import_publisher.build_client", lambda: client
    )
    monkeypatch.setattr(
        "app.services.datahub_codegen_publisher.build_client", lambda: client
    )
    monkeypatch.setattr(
        "app.services.datahub_trend_publisher.build_client", lambda: client
    )
    monkeypatch.setattr(
        "app.services.datahub_optimization_publisher.build_client", lambda: client
    )
    monkeypatch.setattr(
        "app.services.datahub_procurement_publisher.build_client", lambda: client
    )
    monkeypatch.setattr(
        "app.services.datahub_grn_import_publisher.build_client", lambda: client
    )
    # The trust gate polls DataHub for the freshness result it just wrote, to ride
    # out the run-event index's refresh lag. The fake answers instantly, so the
    # sleep between attempts is pure test latency.
    monkeypatch.setattr(
        "app.services.datahub_trend_publisher._FRESHNESS_POLL_DELAY_S", 0
    )
    return client


@pytest_asyncio.fixture
async def db_session():
    """Yields an isolated transaction-scoped session database instance."""
    async with TestingSessionLocal() as session:
        yield session
        await session.rollback()

@pytest_asyncio.fixture
async def client(db_session: AsyncSession):
    """Provides an AsyncClient for testing FastAPI route controllers with dependencies overridden."""
    app = create_app()

    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as ac:
        yield ac
