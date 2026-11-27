from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import PurePosixPath

from sqlalchemy.exc import IntegrityError

from cargo_seal.ingestion.contracts import FormContracts
from cargo_seal.ingestion.excel import InvalidWorkbook, UploadTooLarge, parse_workbook
from cargo_seal.persistence import repository
from cargo_seal.settings import Settings
from cargo_seal.workflow import observe_vessel


@dataclass(frozen=True, slots=True)
class IntakeResult:
    id: int
    duplicate: bool
    sha256: str
    form_version: str
    warnings: list[str]


class IntakeService:
    def __init__(
        self, session_factory, settings: Settings, contracts: FormContracts
    ):
        self.sessions = session_factory
        self.settings = settings
        self.contracts = contracts

    def ingest(
        self, data: bytes, filename: str, *, now: datetime | None = None
    ) -> IntakeResult:
        filename = PurePosixPath(filename.replace("\\", "/")).name
        if (
            not filename.lower().endswith(".xlsx")
            or len(filename) > 255
            or any(ord(c) < 32 for c in filename)
        ):
            raise InvalidWorkbook("Expected a valid .xlsx filename")
        if len(data) > self.settings.max_upload_bytes:
            raise UploadTooLarge("Workbook exceeds upload limit")
        digest = sha256(data).hexdigest()

        def result(record, duplicate):
            return IntakeResult(
                record.id,
                duplicate,
                digest,
                record.form_version,
                record.warnings,
            )

        with self.sessions() as session:
            if existing := repository.find_hash(session, digest):
                return result(existing, True)
        declaration = parse_workbook(data, self.settings, self.contracts)
        try:
            with self.sessions.begin() as session:
                record = repository.insert_request(
                    session,
                    declaration,
                    digest,
                    filename,
                    data,
                    now or datetime.now(timezone.utc),
                )
                observe_vessel(session, declaration.summary)
                return result(record, False)
        except IntegrityError:
            # Concurrent replays: uniqueness is the final arbiter, not the first SELECT.
            with self.sessions() as session:
                if existing := repository.find_hash(session, digest):
                    return result(existing, True)
            raise
