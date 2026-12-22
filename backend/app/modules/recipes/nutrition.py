"""Read only explicit per-serving source values; never infer a nutrition basis."""
from decimal import Decimal, InvalidOperation
import re
from app.modules.recipes.schemas import NutritionView
from app.modules.nutrition.calculations import protein_score,fibre_score,protein_band,display_score,rounding_crosses_threshold,PROTEIN_THRESHOLDS


def decimal_string(value: Decimal | None) -> str | None:
    if value is None:
        return None
    return format(value,'f').rstrip('0').rstrip('.') if '.' in format(value,'f') else format(value,'f')


def source_nutrition(text: str | None, yield_changed: bool = False, thresholds=PROTEIN_THRESHOLDS) -> NutritionView:
    if not text or not re.search(r'\b(?:pro\s+portion|per\s+(?:serving|portion))\b',text,re.I):
        return NutritionView()
    number = r'(-?\d+(?:[.,]\d{1,8})?)'
    values = {}
    invalid = False
    labels = {'protein_g':r'protein|eiweiß|eiweiss','fibre_g':r'fibre|fiber|ballaststoffe?',
              'carbs_g':r'carbohydrates?|carbs|kohlenhydrate|kh','fat_g':r'fat|fett'}
    calorie = re.findall(r'(?<![\d.,])'+number+r'\s*kcal\b',text,re.I)
    calorie += re.findall(r'\bkcal\s*[:=]\s*'+number+r'(?![\d.,])',text,re.I)
    candidates = {'kcal':calorie}
    for key,label in labels.items():
        candidates[key] = re.findall(r'(?<![\d.,])'+number+r'\s*g\s*(?:'+label+r')\b',text,re.I)
        candidates[key] += re.findall(r'\b(?:'+label+r')\s*[:=]?\s*'+number+r'\s*g\b',text,re.I)
    for key,found in candidates.items():
        try:
            distinct = {Decimal(value.replace(',','.')) for value in found}
            value = next(iter(distinct)) if len(distinct)==1 else None
            if len(distinct)>1 or (value is not None and not 0 <= value < Decimal('10000000000')):
                invalid = True
            values[key] = value if value is not None and 0 <= value < Decimal('10000000000') else None
        except InvalidOperation:
            values[key] = None
    known = sum(value is not None for value in values.values())
    status = 'unknown' if not known else ('complete' if known==5 else 'partial')
    if invalid or (known and yield_changed):
        status = 'needs_review'
    calories, protein, fibre = values['kcal'], values['protein_g'], values['fibre_g']
    p_score=protein_score(calories,protein) if not (yield_changed or invalid) else None
    f_score=fibre_score(calories,fibre) if not (yield_changed or invalid) else None
    band=protein_band(p_score,thresholds)
    return NutritionView(**{key:decimal_string(value) for key,value in values.items()},protein_score=decimal_string(p_score),
                         fibre_score=decimal_string(f_score),protein_score_display=display_score(p_score),fibre_score_display=display_score(f_score),
                         protein_rounding_crosses_threshold=rounding_crosses_threshold(p_score,thresholds),protein_band=band,status=status,basis='source_serving' if yield_changed else 'serving')
