from dataclasses import dataclass

from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from cairn.applications.service import ApplicationService
from cairn.core.config import Settings, get_settings
from cairn.database.base import make_engine, make_session_factory
from cairn.discovery.service import DiscoveryService
from cairn.embeddings.service import EmbeddingService
from cairn.evaluation.service import EvaluationService
from cairn.integrations.github.service import GitHubService
from cairn.llm.credential_store import CredentialStore
from cairn.llm.service import LLMService
from cairn.notifications.service import NotificationService
from cairn.profile.service import ProfileService
from cairn.tailoring.service import TailoringService


@dataclass
class Runtime:
    settings: Settings
    engine: Engine
    factory: sessionmaker[Session]
    profiles: ProfileService
    discovery: DiscoveryService
    evaluation: EvaluationService
    github: GitHubService
    tailoring: TailoringService
    applications: ApplicationService
    llm: LLMService
    embeddings: EmbeddingService
    notifications: NotificationService


def create_runtime(
    settings: Settings | None = None, *, llm_credential_store: CredentialStore | None = None
) -> Runtime:
    settings = settings or get_settings()
    engine = make_engine(settings)
    factory = make_session_factory(engine)
    llm = LLMService(factory, settings, credential_store=llm_credential_store)
    return Runtime(
        settings=settings,
        engine=engine,
        factory=factory,
        profiles=ProfileService(factory, settings),
        discovery=DiscoveryService(factory, settings),
        evaluation=EvaluationService(factory),
        github=GitHubService(factory),
        tailoring=TailoringService(factory, settings),
        applications=ApplicationService(factory, settings),
        llm=llm,
        embeddings=EmbeddingService(factory, settings, llm),
        notifications=NotificationService(factory),
    )
