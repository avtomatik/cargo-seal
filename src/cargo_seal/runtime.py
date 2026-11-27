from cargo_seal.ingestion.contracts import load_contracts
from cargo_seal.persistence.database import make_engine, require_current_schema, sessions
from cargo_seal.service import IntakeService


class Runtime:
    def __init__(self, settings):
        self.settings = settings
        self.contracts = load_contracts(settings.forms_file)
        self.engine = make_engine(settings.database_url)
        self.sessions = sessions(self.engine)
        self.intake = IntakeService(self.sessions, settings, self.contracts)

    def check(self):
        require_current_schema(self.engine)

    def close(self):
        self.engine.dispose()
