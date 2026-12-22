from alembic import context

from app.core.config import Settings
from app.core.database import create_database_engine

from app.core.models import Base
from app.modules.accounts import models as account_models
from app.modules.recipes import models as recipe_models
from app.modules.imports import models as import_models

from app.modules.rounds import models as round_models

from app.modules.plans import models as plan_models

from app.modules.nutrition import models as nutrition_models
from app.modules.inventory import models as inventory_models
from app.modules.shopping import models as shopping_models
from app.modules.planner import models as planner_models

target_metadata = Base.metadata
# Request time limits do not fit schema changes: on a busy disk one CREATE TABLE took over 2 seconds.
engine = create_database_engine(Settings(), connect_timeout=30, statement_timeout_ms=0)
with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
