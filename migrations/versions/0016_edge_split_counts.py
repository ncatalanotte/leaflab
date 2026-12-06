from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE leaflab.leaves
            ADD COLUMN edge_splits_left integer CHECK (edge_splits_left BETWEEN 0 AND 9999),
            ADD COLUMN edge_splits_right integer CHECK (edge_splits_right BETWEEN 0 AND 9999);
    """)


def downgrade():
    raise RuntimeError("Restore a verified backup before removing edge split counts.")
