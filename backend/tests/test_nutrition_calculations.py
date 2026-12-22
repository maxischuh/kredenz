from decimal import Decimal as D
import pytest
from app.modules.nutrition.calculations import Profile,Input,NutritionConflict,calculate,display_score,protein_score,fibre_score,protein_band,rounding_crosses_threshold,intake,total_intake


def test_documented_scores_portions_and_half_up_display():
    assert display_score(protein_score(D(580),D(42)))=='0.72'
    assert display_score(fibre_score(D(580),D(14)))=='2.41'
    assert protein_score(D(1160),D(84))==protein_score(D(580),D(42))
    assert fibre_score(D(1160),D(28))==fibre_score(D(580),D(14))
    assert display_score(D('.645'))=='0.65'
    assert display_score(D('1.005'))=='1.01'
    assert protein_score(D(0),D(0)) is None
    assert protein_score(D(-1),D(42)) is None
    assert protein_score(None,D(42)) is None
    assert fibre_score(D(580),None) is None


@pytest.mark.parametrize('grams,band',[('25','moderate'),('32.5','good'),('40','high'),('50','very_high')])
def test_exact_thresholds_use_unrounded_decimal(grams,band):
    value=protein_score(D(500),D(grams));assert protein_band(value)==band
    just_below=value-D('.000001')
    assert protein_band(just_below)!=band
    assert rounding_crosses_threshold(just_below) is True
    assert protein_band(D('.1'))=='low'


def test_recipe_arithmetic_uses_edible_grams_and_actual_yield():
    first=Profile({'kcal':D(150),'protein_g':D(10)})
    second=Profile({'kcal':D(200),'protein_g':D(30)})
    result=calculate([Input('one',D(200),first),Input('two',D(100),second)],D(2))
    assert result['kcal'].value==D(250) and result['protein_g'].value==D(25)
    assert result['kcal'].coverage.complete is True
    assert result['fibre_g'].value is None
    assert protein_score(result['kcal'].value,result['protein_g'].value)==D(1)
    drained=calculate([Input('can-edible-part',D(240),first)],D(1))
    assert drained['kcal'].value==D(360)


def test_coverage_is_metric_specific_and_never_treats_unknown_as_zero():
    first=Profile({'kcal':D(100),'protein_g':D(20),'fibre_g':None})
    second=Profile({'kcal':D(200),'protein_g':None,'fibre_g':D(4)})
    result=calculate([Input('a',D(100),first),Input('b',D(50),second)],D(1))
    assert result['kcal'].value==D(200)
    assert result['protein_g'].value is None and result['protein_g'].known_value==D(20)
    assert result['protein_g'].coverage.known_inputs==1
    assert result['protein_g'].coverage.total_inputs==2
    assert result['protein_g'].coverage.known_edible_g==D(100)
    assert result['protein_g'].coverage.total_edible_g==D(150)
    assert protein_score(result['kcal'].value,result['protein_g'].value) is None
    missing_mass=calculate([Input('unknown',None,first)],D(1))
    assert missing_mass['kcal'].value is None and missing_mass['kcal'].coverage.total_edible_g is None
    assert calculate([Input('unconfirmed',D(100),first,False)],D(1))['kcal'].value is None
    assert calculate([],D(1))['kcal'].value is None
    uncertain_zero=calculate([Input('known',D(100),first),Input('unconfirmed-zero',D(0),first,False)],D(1))
    assert uncertain_zero['kcal'].value is None
    assert uncertain_zero['kcal'].coverage.total_edible_g is None


def test_personal_daily_and_weekly_intake_uses_absolute_totals():
    meal={'kcal':D(580),'protein_g':D(42),'fibre_g':D(14)}
    lunch=intake(meal,D('.5'));dinner=intake(meal,D('1.5'))
    day=total_intake([lunch,dinner])
    assert day['kcal']==D(1160) and day['protein_g']==D(84)
    assert protein_score(day['kcal'],day['protein_g'])==protein_score(D(580),D(42))
    incomplete=total_intake([meal,{'kcal':D(100),'protein_g':None}])
    assert incomplete['protein_g'] is None
    assert total_intake([])['kcal'] is None


@pytest.mark.parametrize('value',['-1','NaN','Infinity'])
def test_invalid_nutrients_are_rejected(value):
    with pytest.raises(NutritionConflict):Profile({'protein_g':D(value)})
    with pytest.raises(NutritionConflict):protein_score(D(100),D(value))
    with pytest.raises(NutritionConflict):Input('a',D(value),None)


def test_duplicate_component_input_identity_cannot_silently_double_count():
    item=Input('component-input',D(100),Profile({'kcal':D(200)}))
    with pytest.raises(NutritionConflict,match='DUPLICATE_NUTRITION_INPUT'):
        calculate([item,item],D(2))
