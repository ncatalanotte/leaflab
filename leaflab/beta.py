from sqlalchemy import text

from .db import insert, one, transaction

CONSENT_VERSION = "growth-records-v1"
CONSENT_TEXT = (
    "I agree to contribute structured plant and leaf measurements to improve LeafLab's "
    "growth forecasts. LeafLab excludes my sign-in details, photos, captions, and free-text notes. "
    "My journal stays private. I can stop future use in Settings. Models already released may "
    "still reflect data used to train them."
)


class Beta:
    def __init__(self, engine, config):
        self.engine = engine
        self.config = config

    def admits(self, user_id):
        with self.engine.begin() as conn:
            return conn.execute(
                text("SELECT leaflab.admit_beta(:id, :allow, :capacity)"),
                {
                    "id": user_id,
                    "allow": self.config.beta_signup,
                    "capacity": self.config.beta_capacity,
                },
            ).scalar_one()

    def choice(self, owner):
        with transaction(self.engine, owner) as conn:
            return one(
                conn,
                """SELECT version, opted_in FROM leaflab.research_choices
                WHERE owner_id=:owner ORDER BY created_at DESC, id DESC LIMIT 1""",
                owner=owner.id,
            )

    def choose(self, owner, opted_in):
        with transaction(self.engine, owner) as conn:
            insert(
                conn,
                "research_choices",
                owner_id=owner.id,
                version=CONSENT_VERSION,
                opted_in=opted_in,
            )
