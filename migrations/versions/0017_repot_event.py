from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE leaflab.pot_events
            DROP CONSTRAINT pot_events_kind_check,
            ADD CONSTRAINT pot_events_kind_check
                CHECK (kind IN ('Watered', 'Repotted', 'Substrate changed', 'Other'));
    """)


def downgrade():
    raise RuntimeError("Restore a verified backup before removing repot events.")
