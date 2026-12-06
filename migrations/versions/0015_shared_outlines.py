from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE leaflab.plants ADD COLUMN outline_source_plant_id uuid,
            ADD FOREIGN KEY (owner_id, outline_source_plant_id)
                REFERENCES leaflab.plants(owner_id, id) ON DELETE SET NULL (outline_source_plant_id);
    """)


def downgrade():
    raise RuntimeError(
        "Restore a verified backup before removing shared outline defaults."
    )
