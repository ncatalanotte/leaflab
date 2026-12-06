from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = depends_on = None


def upgrade():
    op.execute(
        "ALTER TABLE leaflab.leaves ADD COLUMN cut_off boolean NOT NULL DEFAULT false"
    )


def downgrade():
    raise RuntimeError(
        "Restore a verified backup before removing leaf cut-off records."
    )
