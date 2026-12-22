from dataclasses import dataclass
from sqlalchemy import insert,select,text
from app.modules.nutrition.bls import read_bls,ATTRIBUTION,LICENSE_URL,SOURCE_URL,MODIFICATIONS,BLS_VERSION,BLS_RELEASE
from app.modules.nutrition.models import FoodDataset,FoodEntry


@dataclass(frozen=True)
class ImportResult:
    created:int
    unchanged:int
    reactivated:bool=False


def import_bls(db,data_path,components_path,clock,version=BLS_VERSION):
    parsed=read_bls(data_path,components_path,version)
    # A separate namespace serializes public source imports across local CLI processes.
    db.execute(text('SELECT pg_advisory_xact_lock(738451,1)'))
    known=db.scalar(select(FoodDataset).where(FoodDataset.digest==parsed.digest,FoodDataset.components_digest==parsed.components_digest))
    if known and known.active:return ImportResult(0,len(parsed.foods))
    now=clock()
    for previous in db.scalars(select(FoodDataset).where(FoodDataset.source=='bls',FoodDataset.active.is_(True))):
        previous.active=False;previous.revision+=1;previous.updated_at=now
    db.flush()
    if known:
        known.active=True;known.revision+=1;known.updated_at=now;db.flush()
        return ImportResult(0,len(parsed.foods),True)
    dataset=FoodDataset(source='bls',version=BLS_VERSION,release=BLS_RELEASE,digest=parsed.digest,
        components_digest=parsed.components_digest,active=True,attribution=ATTRIBUTION,license_url=LICENSE_URL,
        source_url=SOURCE_URL,modifications=MODIFICATIONS,updated_at=now)
    db.add(dataset);db.flush()
    for start in range(0,len(parsed.foods),500):
        rows=[{'dataset_id':dataset.id,'source_key':food.code,'name_de':food.name_de,'name_en':food.name_en,
               **food.values,'provenance':food.provenance,'updated_at':now} for food in parsed.foods[start:start+500]]
        db.execute(insert(FoodEntry),rows)
    db.flush()
    return ImportResult(len(parsed.foods),0)
