"""Shared base class for tests that need the dedicated PostgreSQL test database."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.database import Base, DATABASE_URL, DB_NAME
from app.models import ImportJob, StoredFile, User, UserProfile
from app.services import file_storage


TEST_DB_NAME = os.getenv("TEST_DB_NAME", "")


def enable_vectors(engine) -> None:
    """Tables with vectors need the pgvector extension in the test database."""
    with engine.begin() as connection:
        connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))


@unittest.skipUnless(TEST_DB_NAME, "Set TEST_DB_NAME to run dedicated PostgreSQL integration tests")
class DatabaseTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if TEST_DB_NAME == DB_NAME or "test" not in TEST_DB_NAME.lower():
            raise RuntimeError("TEST_DB_NAME must differ from DB_NAME and contain the word 'test'")
        cls.engine = create_engine(DATABASE_URL.set(database=TEST_DB_NAME), echo=False)
        enable_vectors(cls.engine)

    @classmethod
    def tearDownClass(cls):
        cls.engine.dispose()

    def setUp(self):
        Base.metadata.drop_all(self.engine)
        Base.metadata.create_all(self.engine)
        self.addCleanup(Base.metadata.drop_all, self.engine)

        upload_directory = tempfile.TemporaryDirectory()
        self.addCleanup(upload_directory.cleanup)
        self.upload_root = Path(upload_directory.name).resolve()
        root_patch = patch.object(file_storage, "UPLOAD_ROOT", self.upload_root)
        root_patch.start()
        self.addCleanup(root_patch.stop)

        self.db = Session(self.engine, expire_on_commit=False)
        self.addCleanup(self.db.close)
        self.user = self.add_user("owner")
        self.other_user = self.add_user("other")

    def add_user(self, name: str, timezone: str = "UTC") -> User:
        user = User(
            name=name, email=f"{name}@nexus.test", age=30, is_active=True,
            profile=UserProfile(timezone=timezone),
        )
        self.db.add(user)
        self.db.commit()
        return user

    def add_file(self, user: User, name: str = "source.csv", content: bytes = b"synthetic") -> StoredFile:
        path = self.upload_root / str(user.id) / f"stored-{name}"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        stored = StoredFile(
            user_id=user.id, original_filename=name, stored_filename=f"{user.id}-{path.name}",
            storage_path=str(path), content_type="text/plain", extension=path.suffix,
            size_bytes=len(content), sha256_hash=file_storage.hashlib.sha256(content).hexdigest(),
        )
        self.db.add(stored)
        self.db.commit()
        return stored

    def add_job(self, stored: StoredFile, module: str, status: str = "awaiting_review", text: str = "Synthetic text") -> ImportJob:
        job = ImportJob(
            user_id=stored.user_id, file_id=stored.id, target_module=module,
            status=status, extracted_text=text, extraction_method="test",
        )
        self.db.add(job)
        self.db.commit()
        return job
